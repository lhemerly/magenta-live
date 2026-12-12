#![windows_subsystem = "windows"]
#[path = "../../stage-core/src/arrangement.rs"]
mod arrangement;
mod audio;
use arrangement::{Arrangement, Instrument};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::HashMap,
    io::{Read, Write},
    os::windows::process::CommandExt,
    process::{Child, Command, Stdio},
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Mutex,
    },
    thread,
    time::{Duration, Instant},
};
use tao::{
    event::{Event, WindowEvent},
    event_loop::{ControlFlow, EventLoopBuilder},
    window::WindowBuilder,
};
use windows_sys::Win32::UI::WindowsAndMessaging::*;
type Args = HashMap<String, String>;
type Res<T> = Result<T, String>;
fn manifest() -> Value {
    serde_json::from_str(include_str!("../../models.json")).unwrap()
}
fn file_for(base: &str) -> String {
    format!("models/{}", manifest()[base]["name"].as_str().unwrap())
}
fn get_file(base: &str) -> Res<()> {
    if !matches!(base, "q8" | "f16") {
        return Err("Choose q8 or f16".into());
    }
    let spec = manifest();
    let name = spec[base]["name"].as_str().unwrap();
    let url = format!(
        "https://huggingface.co/audio-cpp/Magenta-RealTime-3-GGUF/resolve/{}/{}?download=true",
        spec["revision"].as_str().unwrap(),
        name
    );
    std::fs::create_dir_all("models").map_err(|e| e.to_string())?;
    let dest = file_for(base);
    let path = if std::path::Path::new(&dest).exists() {
        dest.clone()
    } else {
        format!("{dest}.part")
    };
    if path != dest && std::fs::metadata(&path).map(|m| m.len()).ok() != spec[base]["size"].as_u64()
    {
        let curl = std::path::PathBuf::from(
            std::env::var_os("SystemRoot").ok_or("Missing Windows directory")?,
        )
        .join("System32/curl.exe");
        if !Command::new(curl)
            .args([
                "--fail",
                "--location",
                "--retry",
                "4",
                "-C",
                "-",
                "-o",
                &path,
                &url,
            ])
            .status()
            .map_err(|e| e.to_string())?
            .success()
        {
            return Err("Download interrupted. Retry to resume.".into());
        }
    }
    let mut h = Sha256::new();
    std::io::copy(
        &mut std::fs::File::open(&path).map_err(|e| e.to_string())?,
        &mut h,
    )
    .map_err(|e| e.to_string())?;
    if format!("{:x}", h.finalize()) != spec[base]["sha256"] {
        return Err("Wrong checksum. Move the incorrect model or partial file aside.".into());
    }
    if path != dest {
        std::fs::rename(path, dest).map_err(|e| e.to_string())?
    }
    Ok(())
}
fn cmd(name: &str) -> Command {
    let mut c = Command::new(std::env::current_exe().unwrap().with_file_name(name));
    c.creation_flags(0x08000000);
    c
}
fn cards() -> Vec<Value> {
    let mut cards = vec![];
    let b = cmd("budget.exe")
        .output()
        .map(|r| String::from_utf8_lossy(&r.stdout).to_string())
        .unwrap_or_default();
    if let Ok(out) = cmd("audiocpp_cli.exe").arg("--list-devices").output() {
        for line in String::from_utf8_lossy(&out.stdout).lines() {
            let Some(rest) = line.strip_prefix("Vulkan:") else {
                continue;
            };
            let Some((n, _)) = rest.split_once(' ') else {
                continue;
            };
            let Some(label) = rest.split('"').nth(1) else {
                continue;
            };
            let rows: Vec<_> = b
                .lines()
                .map(|r| r.splitn(3, '\t').collect::<Vec<_>>())
                .filter(|r| r.get(2) == Some(&label))
                .collect();
            let (t, f) = if rows.len() == 1 {
                (
                    rows[0][0].parse::<i64>().unwrap_or(0),
                    rows[0][1].parse::<i64>().unwrap_or(-1),
                )
            } else {
                (0, -1)
            };
            cards.push(json!({"id":n,"label":label,"total":t,"free":f}))
        }
    }
    cards
}
fn idle() -> Value {
    json!({"state":"idle","muted":true,"level":0.15,"db":-90,"quality":"No signal","message":"Select input and output. Start checks the model before opening input."})
}
#[derive(Clone)]
struct Session {
    status: Arc<Mutex<Value>>,
    stop: Arc<AtomicBool>,
    child: Arc<Mutex<Option<Child>>>,
    last: Arc<Mutex<Instant>>,
}
impl Session {
    fn kill(&self) {
        if let Some(c) = self.child.lock().unwrap().as_mut() {
            let _ = c.kill();
        }
    }
    fn run(&self, a: Args) -> Res<()> {
        let get = |k: &str| {
            a.get(k)
                .map(String::as_str)
                .ok_or_else(|| format!("Missing {k}"))
        };
        let num = |k: &str| -> Res<u32> { get(k)?.parse().map_err(|_| format!("Invalid {k}")) };
        let (i, o) = (num("input")?, num("output")?);
        let mut parts = vec![];
        if get("bass")? == "1" {
            parts.push(Instrument::Bass)
        }
        if get("drums")? == "1" {
            parts.push(Instrument::Drums)
        }
        for name in get("named")?.split(',') {
            parts.push(match name {
                "piano" => Instrument::Piano,
                "organ" => Instrument::Organ,
                "pads" => Instrument::Pads,
                "strings" => Instrument::Strings,
                "guitar" => Instrument::Guitar,
                _ => continue,
            })
        }
        if get("other")? == "1" && get("named")?.is_empty() {
            parts.push(Instrument::Other)
        }
        let plan = Arrangement::build(&parts, get("style")?).ok_or("Choose instruments.")?;
        let variant = get("variant")?;
        let base = match variant {
            "f16" => "f16",
            "original" => "original",
            "q4_k" | "q5_0" | "q6_k" | "q8" => "q8",
            _ => return Err("Unknown precision".into()),
        };
        let model = file_for(base);
        let spec = manifest();
        let mut file = std::fs::File::open(&model)
            .map_err(|_| "Use Get model in the Start menu, then refresh.")?;
        let mut h = Sha256::new();
        let mut buf = vec![0u8; 4194304];
        loop {
            if self.stop.load(Ordering::Acquire) {
                return Ok(());
            }
            let n = file.read(&mut buf).map_err(|_| "Cannot read model.")?;
            if n == 0 {
                break;
            }
            h.update(&buf[..n])
        }
        if format!("{:x}", h.finalize()) != spec[base]["sha256"] {
            return Err("Incorrect checkpoint for the selected precision.".into());
        }
        let device = get("device")?;
        let card = cards()
            .into_iter()
            .find(|d| d["id"] == device)
            .ok_or("Vulkan adapter unavailable.")?;
        if (1..8300000000i64).contains(&card["total"].as_i64().unwrap_or(0)) {
            return Err("8 GB dedicated VRAM minimum.".into());
        }
        if base=="original" && card["total"].as_i64().unwrap_or(0)<spec[base]["size"].as_i64().unwrap() {
            return Err("Original FP32 requires a confirmed larger GPU. Try Q8 or F16.".into());
        }
        if (0..spec[base]["size"].as_i64().unwrap()).contains(&card["free"].as_i64().unwrap_or(-1))
        {
            return Err("GPU budget below checkpoint size. Free GPU memory.".into());
        }
        let mut engine = cmd("audiocpp_cli.exe");
        engine.args([
            "--model",
            &model,
            "--family",
            "magenta_realtime_3",
            "--task",
            "gen",
            "--backend",
            "vulkan",
            "--device",
            device,
            "--threads",
            get("threads")?,
            "--out-format",
            "float32",
            "--mode",
            "streaming",
            "--audio",
            "-",
            "--input-rate",
            "48000",
            "--input-channels",
            "2",
            "--input-format",
            "s16le",
            "--text",
            &plan.style_prompt,
            "--request-option",
            &format!("target_role={}", plan.target_role),
        ]);
        if variant != base {
            engine.args([
                "--session-option",
                &format!("magenta_realtime_3.weight_type={variant}"),
            ]);
        }
        for k in ["temperature", "top_k", "seed"] {
            engine
                .arg("--request-option")
                .arg(format!("{}={}", k, get(k)?));
        }
        let (mut w, mut r) = {
            let mut lock = self.child.lock().unwrap();
            if self.stop.load(Ordering::Acquire) {
                return Ok(());
            }
            let mut c = engine
                .stdin(Stdio::piped())
                .stdout(Stdio::piped())
                .stderr(Stdio::null())
                .env_remove("MRT3_STREAM_PCM_PATH")
                .env("MRT3_STREAM_PCM_ONLY", "1")
                .spawn()
                .map_err(|_| "Cannot launch engine. Check Vulkan installation.")?;
            let pair = (c.stdin.take().unwrap(), c.stdout.take().unwrap());
            *lock = Some(c);
            pair
        };
        let mut out = [0u8; 15360];
        let mut times = Vec::new();
        let err = "Vulkan inference stopped. Check GPU driver and free memory.";
        for n in 0..61 {
            let now = Instant::now();
            w.write_all(&[0; 7680]).map_err(|_| err)?;
            if n == 0 {
                continue;
            }
            r.read_exact(&mut out).map_err(|_| err)?;
            if !out
                .chunks_exact(4)
                .all(|v| f32::from_le_bytes(v.try_into().unwrap()).is_finite())
            {
                return Err("Invalid model output.".into());
            }
            if n > 10 {
                times.push(now.elapsed().as_secs_f64() * 1000.)
            }
        }
        times.sort_by(f64::total_cmp);
        let avg = times.iter().sum::<f64>() / 50.;
        let msg = format!("{avg:.1} ms mean · {:.1} ms p95", times[47]);
        if avg > 40. || times[47] > 40. {
            return Err(format!("Missed 40 ms budget. {msg}. Input stayed closed."));
        }
        if self.stop.load(Ordering::Acquire) {
            return Ok(());
        }
        if std::env::args().any(|v| v == "--check") {
            println!("Verified Base {variant} Vulkan · {msg} · input closed");
            return Ok(());
        }
        struct Resolution(bool);
        impl Drop for Resolution {
            fn drop(&mut self) {
                if self.0 {
                    unsafe {
                        windows_sys::Win32::Media::timeEndPeriod(1);
                    }
                }
            }
        }
        let _resolution = Resolution(unsafe { windows_sys::Win32::Media::timeBeginPeriod(1) == 0 });
        let mut audio = audio::Audio::open(i, o)?;
        *self.last.lock().unwrap() = Instant::now();
        {
            let mut s = self.status.lock().unwrap();
            s["state"] = json!("running");
            s["message"] = json!(format!("Live · {msg} · generated return only."))
        }
        let mut meter = Meter::default();
        while !self.stop.load(Ordering::Acquire) {
            let pcm = audio.read(&self.stop)?;
            w.write_all(&pcm).map_err(|_| err)?;
            r.read_exact(&mut out).map_err(|_| err)?;
            *self.last.lock().unwrap() = Instant::now();
            let mut s = self.status.lock().unwrap();
            meter.feed(&pcm, &mut s);
            let gain = if s["muted"] == false {
                s["level"].as_f64().unwrap_or(0.) as f32
            } else {
                0.
            };
            audio.write(&out, gain)?
        }
        Ok(())
    }
}

#[derive(Default)]
struct Meter {
    n: i64,
    floor: f64,
    hits: std::collections::VecDeque<i64>,
}
impl Meter {
    fn feed(&mut self, pcm: &[u8], s: &mut Value) {
        let mut peak = 0f64;
        for block in pcm.chunks_exact(1920) {
            self.n += 1;
            let rms = (block
                .chunks_exact(2)
                .map(|b| (i16::from_le_bytes([b[0], b[1]]) as f64 / 32768.).powi(2))
                .sum::<f64>()
                / 960.)
                .sqrt();
            peak = peak.max(rms);
            if self.hits.back().is_some_and(|x| self.n - x > 150) {
                self.hits.clear()
            }
            if rms > 0.006f64.max(self.floor * 2.1)
                && self.hits.back().is_none_or(|x| self.n - x >= 28)
            {
                self.hits.push_back(self.n);
                if self.hits.len() > 6 {
                    self.hits.pop_front();
                }
            }
            self.floor = rms.max(self.floor * 0.91)
        }
        s["db"] = json!((20. * peak.max(0.000032).log10()).round() as i32);
        s["bpm"] = Value::Null;
        s["quality"] = json!(if peak > 0.002 {
            "Listening"
        } else {
            "No signal"
        });
        if self.hits.len() >= 5 {
            let gaps: Vec<f64> = self
                .hits
                .iter()
                .zip(self.hits.iter().skip(1))
                .map(|(x, y)| (y - x) as f64)
                .collect();
            let mean = gaps.iter().sum::<f64>() / gaps.len() as f64;
            if (30.0..=120.).contains(&mean)
                && gaps
                    .iter()
                    .all(|x| (x - mean).abs() <= (mean * 0.08).max(2.))
            {
                s["bpm"] = json!((6000. / mean).round() as u32);
                s["quality"] = json!("Steady")
            }
        }
    }
}
struct Controller {
    s: Session,
    worker: Option<thread::JoinHandle<()>>,
}
impl Controller {
    fn stop(&mut self) {
        self.s.stop.store(true, Ordering::Release);
        self.s.kill();
        if let Some(worker) = self.worker.take() {
            let _ = worker.join();
        }
        *self.s.status.lock().unwrap() = idle()
    }
    fn request(&mut self, path: &str) -> Res<Value> {
        let (route, query) = path.split_once('?').unwrap_or((path, ""));
        let a: Args = url::form_urlencoded::parse(query.as_bytes())
            .into_owned()
            .collect();
        match route {
            "/api/devices" => {
                let (i, o) = audio::devices();
                return Ok(
                    json!({"inputs":i,"outputs":o,"cards":cards(),"platform":"windows","models":{"original":std::path::Path::new(&file_for("original")).is_file(),"q8":std::path::Path::new(&file_for("q8")).is_file(),"f16":std::path::Path::new(&file_for("f16")).is_file()}}),
                );
            }
            "/api/live/status" => {}
            "/api/live/stop" => self.stop(),
            "/api/live/mute" => {
                let mut state = self.s.status.lock().unwrap();
                state["muted"] = json!(query != "muted=0" || state["state"] != "running")
            }
            "/api/live/level" => {
                let x = a
                    .get("level")
                    .and_then(|v| v.parse::<f32>().ok())
                    .filter(|x| (0.0..=1.).contains(x))
                    .ok_or("Invalid level")?;
                self.s.status.lock().unwrap()["level"] = json!(x)
            }
            "/api/live/start" => {
                if self.worker.as_ref().is_some_and(|t| !t.is_finished()) {
                    return Err("Already running.".into());
                }
                self.stop();
                self.s.stop = Arc::new(AtomicBool::new(false));
                *self.s.last.lock().unwrap() = Instant::now();
                let s = self.s.clone();
                {
                    let mut st = s.status.lock().unwrap();
                    st["state"] = json!("starting");
                    st["message"] =
                        json!("Checking weights and Vulkan with silence. Input is closed.")
                }
                self.worker = Some(thread::spawn(move || {
                    let timed = Arc::new(AtomicBool::new(false));
                    let flag = timed.clone();
                    let guard = s.clone();
                    let watch = thread::spawn(move || {
                        while !guard.stop.load(Ordering::Acquire) {
                            let secs = if guard.status.lock().unwrap()["state"] == "running" {
                                3
                            } else {
                                260
                            };
                            if guard.last.lock().unwrap().elapsed() > Duration::from_secs(secs) {
                                flag.store(true, Ordering::Release);
                                guard.stop.store(true, Ordering::Release);
                                guard.kill();
                                break;
                            }
                            thread::sleep(Duration::from_millis(100))
                        }
                    });
                    let result = s.run(a);
                    s.stop.store(true, Ordering::Release);
                    s.kill();
                    let _ = watch.join();
                    if let Some(mut c) = s.child.lock().unwrap().take() {
                        let _ = c.wait();
                    }
                    let mut st = s.status.lock().unwrap();
                    *st = idle();
                    if let Err(e) = result {
                        st["state"] = json!("error");
                        st["message"] = json!(e)
                    }
                    if timed.load(Ordering::Acquire) {
                        st["state"] = json!("error");
                        st["message"] = json!("Engine timeout. Audio released.")
                    }
                }))
            }
            _ => return Err("Unknown action".into()),
        }
        Ok(self.s.status.lock().unwrap().clone())
    }
}
fn main() {
    std::env::set_current_dir(std::env::current_exe().unwrap().parent().unwrap()).unwrap();
    #[link(name = "kernel32")]
    extern "system" {
        fn SetErrorMode(mode: u32) -> u32;
    }
    unsafe {
        SetErrorMode(1 | 2);
    }
    if std::env::args().nth(1).as_deref() == Some("--get") {
        if let Err(e) = get_file(&std::env::args().nth(2).unwrap_or_default()) {
            eprintln!("{e}");
            std::process::exit(1)
        }
        println!("Model verified.");
        return;
    }
    if std::env::args().any(|v| v == "--inspect") {
        println!("{}", json!(cards()));
        return;
    }
    let mut ctl = Controller {
        s: Session {
            status: Arc::new(Mutex::new(idle())),
            stop: Arc::new(AtomicBool::new(true)),
            child: Arc::new(Mutex::new(None)),
            last: Arc::new(Mutex::new(Instant::now())),
        },
        worker: None,
    };
    if std::env::args().any(|v| v == "--check") {
        let dev = std::env::args()
            .nth(2)
            .and_then(|v| v.parse::<u32>().ok())
            .unwrap_or(0);
        let variant = std::env::args().nth(3).unwrap_or("q8".into());
        ctl.request(&format!("/api/live/start?variant={variant}&input=0&output=0&bass=1&drums=1&named=&other=0&style=Warm+analog+soul&temperature=1&seed=0&top_k=30&threads=4&device={dev}")).unwrap();
        ctl.worker.take().unwrap().join().unwrap();
        let st = ctl.s.status.lock().unwrap();
        if st["state"] == "error" {
            eprintln!("{}", st["message"]);
            std::process::exit(1)
        }
        return;
    }
    let smoke = std::env::args().nth(1).as_deref() == Some("--window-test");
    let events = EventLoopBuilder::<String>::with_user_event().build();
    let proxy = events.create_proxy();
    let window = WindowBuilder::new()
        .with_title("Magenta Live")
        .with_inner_size(tao::dpi::LogicalSize::new(1080., 870.))
        .build(&events)
        .unwrap();
    let web = match wry::WebViewBuilder::new()
        .with_custom_protocol("magenta".into(), |_, req| {
            let page = include_bytes!("../../rehearsal-ui/panel.html");
            let ok = req.uri().path() == "/";
            wry::http::Response::builder()
                .status(if ok { 200 } else { 404 })
                .header("Content-Type", "text/html; charset=utf-8")
                .header("Cache-Control", "no-store")
                .body(std::borrow::Cow::Borrowed(if ok { &page[..] } else { &[][..] }))
                .unwrap()
        })
        .with_url("magenta://localhost/")
        .with_navigation_handler(|u| matches!(u.as_str(),"http://magenta.localhost/"|"https://magenta.localhost/"))
        .with_new_window_req_handler(|_, _| wry::NewWindowResponse::Deny)
        .with_ipc_handler(move |req| {
            if req.uri().host()==Some("magenta.localhost") {
                let _ = proxy.send_event(req.body().to_owned());
            }
        })
        .build(&window)
    {
        Ok(w) => w,
        Err(_) => {
            popup(
                "Install Microsoft Edge WebView2 Runtime to open Magenta Live.",
                MB_OK,
            );
            return;
        }
    };
    let mut heartbeat = Instant::now();
    let launched = heartbeat;
    let mut tested = heartbeat;
    events.run(move |ev, _, ctrl| {
        *ctrl = ControlFlow::WaitUntil(Instant::now() + Duration::from_secs(1));
        let _ = &window;
        if smoke && launched.elapsed()>Duration::from_secs(35){std::process::exit(3)}
        if smoke && tested.elapsed()>Duration::from_millis(500){
         tested=Instant::now();
         let _=web.evaluate_script("if(typeof state!=='undefined' && state?.state==='idle' && state.muted && document.querySelector('#variant')?.options.length===6 && !refreshBusy && document.querySelector('#modelInfo').textContent.length>10 && document.querySelector('#render').disabled){let v=document.querySelector('#variant');v.value='original';v.dispatchEvent(new Event('change'));if(document.querySelector('#modelInfo').textContent.includes('FP32'))window.ipc.postMessage('desktop-ready')}");
        }
        match ev {
            Event::UserEvent(body) => {
                if smoke && body.starts_with('[') {
                  let _=std::fs::write("window-ipc.ok",b"WebView2 sent an API request");
                }
                if smoke && body=="desktop-ready" {
                  window.set_title("Magenta Live - smoke passed");
                  std::fs::write("window-test.ok",b"window, IPC, idle mute, precision selector").unwrap();
                  *ctrl=ControlFlow::Exit;return
                }
                if let Ok((id, path)) = serde_json::from_str::<(u64, String)>(&body) {
                    heartbeat = Instant::now();
                    let (value, error) = match ctl.request(&path) {
                        Ok(v) => (v, Value::Null),
                        Err(e) => (Value::Null, json!(e)),
                    };
                    let _ = web.evaluate_script(&format!("complete({id},{value},{error})"));
                }
            }
            Event::WindowEvent {
                event: WindowEvent::CloseRequested,
                ..
            } => {
                if !ctl.worker.as_ref().is_some_and(|t| !t.is_finished())
                    || popup(
                        "Stop the session, release the model and close?",
                        MB_YESNO | MB_DEFBUTTON2,
                    ) == IDYES
                {
                    ctl.stop();
                    *ctrl = ControlFlow::Exit
                }
                heartbeat = Instant::now()
            }
            Event::LoopDestroyed => ctl.stop(),
            _ => {
                if ctl.worker.is_some() && heartbeat.elapsed() > Duration::from_secs(15) {
                    ctl.stop();
                }
            }
        }
    });
}
fn popup(msg: &str, style: u32) -> i32 {
    unsafe {
        MessageBoxW(
            std::ptr::null_mut(),
            msg.encode_utf16().chain([0]).collect::<Vec<_>>().as_ptr(),
            windows_sys::core::w!("Magenta Live"),
            style,
        )
    }
}
