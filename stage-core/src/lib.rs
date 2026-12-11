//! Wet-only output gate for live accompaniment. Keep the dry channel at the mixer.
#![forbid(unsafe_code)]

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum State {
    Muted,
    Ready,
    Playing,
    Fault,
}

pub struct StageGate {
    state: State,
    gain: f32,
    target: f32,
    step: f32,
}

impl Default for StageGate {
    fn default() -> Self {
        Self {
            state: State::Muted,
            gain: 0.0,
            target: 0.35,
            step: 1.0 / 960.0,
        }
    }
}

impl StageGate {
    pub fn state(&self) -> State {
        self.state
    }

    /// Call after the engine is warm and its stream has been checked.
    /// Readiness alone cannot make the output audible.
    pub fn ready(&mut self) {
        self.state = State::Ready;
        self.gain = 0.0;
    }

    /// Only deliberate arming can make a warm engine audible.
    pub fn arm(&mut self) -> bool {
        if self.state != State::Ready {
            return false;
        }
        self.state = State::Playing;
        true
    }

    pub fn mute(&mut self) {
        self.gain = 0.0;
        if self.state != State::Fault {
            self.state = State::Muted;
        }
    }

    pub fn fault(&mut self) {
        self.gain = 0.0;
        self.state = State::Fault;
    }

    pub fn set_level(&mut self, level: f32) -> bool {
        if !level.is_finite() {
            return false;
        }
        self.target = level.clamp(0.0, 1.0);
        true
    }

    /// Engine must provide exactly one stereo sample per callback frame.
    /// No allocation, locking, device access or inference on this path.
    pub fn render(&mut self, wet: Option<&[[f32; 2]]>, out: &mut [[f32; 2]]) {
        if out.is_empty() {
            return;
        }
        if self.state != State::Playing {
            out.fill([0.0; 2]);
            return;
        }
        let Some(wet) =
            wet.filter(|w| w.len() == out.len() && w.iter().flatten().all(|s| s.is_finite()))
        else {
            self.fault();
            out.fill([0.0; 2]);
            return;
        };
        for (sample, channels) in wet.iter().zip(out) {
            self.gain += (self.target - self.gain).clamp(-self.step, self.step);
            *channels = sample.map(|s| s.clamp(-1.0, 1.0) * self.gain);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn starts_silent_and_requires_explicit_arm_after_warmup() {
        let mut gate = StageGate::default();
        let mut out = [[-1.0; 2]; 12];
        let wet = [[0.8; 2]; 12];
        assert!(!gate.arm());
        gate.render(Some(&wet), &mut out);
        assert_eq!(out, [[0.0; 2]; 12]);
        gate.ready();
        gate.render(Some(&wet), &mut out);
        assert_eq!(out, [[0.0; 2]; 12]);
        assert!(gate.arm());
        gate.render(Some(&wet), &mut out);
        assert!(out[0][0] > 0.0 && out[0][0] < 0.01);
    }

    #[test]
    fn late_or_malformed_audio_latches_silent_until_deliberate_rearm() {
        for bad in [None, Some(&[[f32::NAN, 0.0]][..]), Some(&[][..])] {
            let mut gate = StageGate::default();
            gate.ready();
            assert!(gate.arm());
            let mut out = [[0.3; 2]; 1];
            gate.render(bad, &mut out);
            assert_eq!(gate.state(), State::Fault);
            assert_eq!(out, [[0.0; 2]; 1]);
            assert!(!gate.arm());
            gate.render(Some(&[[0.5; 2]]), &mut out);
            assert_eq!(out, [[0.0; 2]; 1]);
            gate.ready();
            assert!(gate.arm());
        }
    }

    #[test]
    fn mute_clears_immediately_and_hot_samples_remain_bounded() {
        let mut gate = StageGate::default();
        assert!(!gate.set_level(f32::NAN));
        assert!(gate.set_level(1.0));
        gate.ready();
        assert!(gate.arm());
        let mut out = [[0.0; 2]; 1920];
        gate.render(Some(&[[2.0, -2.0]; 1920]), &mut out);
        assert!(out.iter().flatten().all(|s| s.abs() <= 1.0));
        assert!(out[1919][0] > 0.99);
        gate.mute();
        gate.render(Some(&[[0.5; 2]; 1920]), &mut out);
        assert_eq!(out, [[0.0; 2]; 1920]);
    }
}

pub mod arrangement;
