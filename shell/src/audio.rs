use serde_json::{json, Value};
use std::{
    mem::size_of,
    ptr::{addr_of, null_mut},
    thread,
    time::{Duration, Instant},
};
use windows_sys::Win32::Media::Audio::*;
fn label(v: &[u16]) -> String {
    String::from_utf16_lossy(&v[..v.iter().position(|&x| x == 0).unwrap_or(v.len())])
}
pub fn devices() -> (Vec<Value>, Vec<Value>) {
    let (mut ins, mut outs) = (vec![], vec![]);
    unsafe {
        for n in 0..waveInGetNumDevs() {
            let mut c = WAVEINCAPSW::default();
            if waveInGetDevCapsW(n as usize, &mut c, size_of::<WAVEINCAPSW>() as u32) == 0 {
                let name = c.szPname;
                ins.push(json!({"id":n.to_string(),"label":format!("{} · {}",n,label(&name))}))
            }
        }
        for n in 0..waveOutGetNumDevs() {
            let mut c = WAVEOUTCAPSW::default();
            if waveOutGetDevCapsW(n as usize, &mut c, size_of::<WAVEOUTCAPSW>() as u32) == 0 {
                let name = c.szPname;
                outs.push(json!({"id":n.to_string(),"label":format!("{} · {}",n,label(&name))}))
            }
        }
    }
    (ins, outs)
}
#[repr(C, align(8))]
struct Slot {
    h: WAVEHDR,
    b: [u8; 7680],
    prepared: bool,
}
impl Slot {
    fn new() -> Box<Self> {
        Box::new(Self {
            h: WAVEHDR::default(),
            b: [0; 7680],
            prepared: false,
        })
    }
    fn done(&self) -> bool {
        unsafe { addr_of!(self.h.dwFlags).read_volatile() & WHDR_DONE != 0 }
    }
}
const N: u32 = size_of::<WAVEHDR>() as u32;
fn ok(x: u32) -> Result<(), String> {
    if x == 0 {
        Ok(())
    } else {
        Err(format!(
            "Windows audio error {x}. Check the selected devices and 48 kHz support."
        ))
    }
}
pub struct Audio {
    input: HWAVEIN,
    output: HWAVEOUT,
    ins: [Box<Slot>; 4],
    outs: [Box<Slot>; 4],
    pos: usize,
    mono: bool,
}
impl Audio {
    pub fn open(i: u32, o: u32) -> Result<Self, String> {
        let mut a = Self {
            input: null_mut(),
            output: null_mut(),
            ins: std::array::from_fn(|_| Slot::new()),
            outs: std::array::from_fn(|_| Slot::new()),
            pos: 0,
            mono: false,
        };
        let mut f = WAVEFORMATEX {
            wFormatTag: 1,
            nChannels: 2,
            nSamplesPerSec: 48000,
            nAvgBytesPerSec: 192000,
            nBlockAlign: 4,
            wBitsPerSample: 16,
            cbSize: 0,
        };
        unsafe {
            ok(waveOutOpen(&mut a.output, o, &f, 0, 0, 0))?;
            if waveInOpen(&mut a.input, i, &f, 0, 0, 0) != 0 {
                a.mono = true;
                f.nChannels = 1;
                f.nAvgBytesPerSec = 96000;
                f.nBlockAlign = 2;
                ok(waveInOpen(&mut a.input, i, &f, 0, 0, 0))?
            }
            for s in &mut a.ins {
                s.h.lpData = s.b.as_mut_ptr();
                s.h.dwBufferLength = if a.mono { 3840 } else { 7680 };
                ok(waveInPrepareHeader(a.input, &mut s.h, N))?;
                s.prepared = true;
                ok(waveInAddBuffer(a.input, &mut s.h, N))?
            }
            for s in &mut a.outs {
                s.h.lpData = s.b.as_mut_ptr();
                s.h.dwBufferLength = 7680;
                ok(waveOutPrepareHeader(a.output, &mut s.h, N))?;
                s.prepared = true;
            }
            ok(waveInStart(a.input))?;
        }
        Ok(a)
    }
    pub fn read(&mut self, stop: &std::sync::atomic::AtomicBool) -> Result<[u8; 7680], String> {
        let s = &mut self.ins[self.pos % 4];
        let start = Instant::now();
        while !s.done() {
            if stop.load(std::sync::atomic::Ordering::Acquire)
                || start.elapsed() > Duration::from_millis(500)
            {
                return Err("Input stalled or disconnected.".into());
            }
            thread::sleep(Duration::from_millis(1))
        }
        if s.h.dwBytesRecorded != s.h.dwBufferLength {
            return Err("Short input block.".into());
        }
        let mut b = s.b;
        if self.mono {
            for (src, out) in s.b.chunks_exact(2).zip(b.chunks_exact_mut(4)) {
                out[..2].copy_from_slice(src);
                out[2..].copy_from_slice(src)
            }
        }
        unsafe { ok(waveInAddBuffer(self.input, &mut s.h, N))? }
        if self.ins[(self.pos + 2) % 4].done() {
            return Err("Processing fell behind. Try closing other GPU applications.".into());
        }
        Ok(b)
    }
    pub fn write(&mut self, pcm: &[u8], gain: f32) -> Result<(), String> {
        let s = &mut self.outs[self.pos % 4];
        if self.pos >= 4 && !s.done() {
            return Err("Playback fell behind.".into());
        }
        for (chunk, out) in pcm.chunks_exact(4).zip(s.b.chunks_exact_mut(2)) {
            let x = f32::from_le_bytes(chunk.try_into().unwrap());
            if !x.is_finite() {
                return Err("Invalid return.".into());
            }
            out.copy_from_slice(&((x.clamp(-1., 1.) * gain * 32767.) as i16).to_le_bytes())
        }
        unsafe { ok(waveOutWrite(self.output, &mut s.h, N))? }
        self.pos += 1;
        Ok(())
    }
}
impl Drop for Audio {
    fn drop(&mut self) {
        unsafe {
            if !self.output.is_null() {
                waveOutReset(self.output);
                for s in &mut self.outs {
                    if s.prepared {
                        waveOutUnprepareHeader(self.output, &mut s.h, N);
                    }
                }
                waveOutClose(self.output);
            }
            if !self.input.is_null() {
                waveInReset(self.input);
                for s in &mut self.ins {
                    if s.prepared {
                        waveInUnprepareHeader(self.input, &mut s.h, N);
                    }
                }
                waveInClose(self.input);
            }
        }
    }
}
