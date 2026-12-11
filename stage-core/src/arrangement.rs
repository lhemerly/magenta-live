//! Maps an instrument picker to one pinned MRT3 accompaniment session.
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum Instrument {
    Bass,
    Drums,
    Piano,
    Organ,
    Guitar,
    Pads,
    Strings,
    Other,
}

impl Instrument {
    fn name(self) -> &'static str {
        match self {
            Self::Bass => "bass",
            Self::Drums => "drums",
            Self::Piano => "piano",
            Self::Organ => "organ",
            Self::Guitar => "guitar",
            Self::Pads => "pads",
            Self::Strings => "strings",
            Self::Other => "other",
        }
    }

    fn role_bit(self) -> u8 {
        match self {
            Self::Bass => 1,
            Self::Drums => 2,
            _ => 4,
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Arrangement {
    pub target_role: &'static str,
    pub style_prompt: String,
}

impl Arrangement {
    /// No selection means a silent return, not unconditioned auto-generation.
    pub fn build(instruments: &[Instrument], style: &str) -> Option<Self> {
        let mut instruments = instruments.to_vec();
        instruments.sort_unstable();
        instruments.dedup();
        let roles = instruments
            .iter()
            .fold(0, |bits, part| bits | part.role_bit());
        let target_role = match roles {
            1 => "bass",
            2 => "drums",
            3 => "bass+drums",
            4 => "other",
            5 => "bass+other",
            6 => "drums+other",
            7 => "bass+drums+other",
            _ => return None,
        };
        let parts: Vec<_> = instruments.into_iter().map(Instrument::name).collect();
        let style = style.trim();
        let style = if style.is_empty() {
            "supportive live accompaniment"
        } else {
            style
        };
        let style_prompt = format!(
            "{style}; accompaniment instruments: {}; instrumental only, leave room for the live vocals",
            parts.join(", ")
        );
        Some(Self {
            target_role,
            style_prompt,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::{Arrangement, Instrument::*};

    #[test]
    fn group_combinations_match_the_pinned_mrt3_engine() {
        for (parts, role) in [
            (&[Bass][..], "bass"),
            (&[Drums][..], "drums"),
            (&[Bass, Drums][..], "bass+drums"),
            (&[Piano][..], "other"),
            (&[Bass, Pads][..], "bass+other"),
            (&[Drums, Strings][..], "drums+other"),
            (&[Organ, Bass, Drums][..], "bass+drums+other"),
        ] {
            assert_eq!(Arrangement::build(parts, "").unwrap().target_role, role);
        }
        let a = Arrangement::build(&[Pads, Bass, Piano, Pads], "  acoustic groove ").unwrap();
        assert_eq!(a.target_role, "bass+other");
        assert!(a.style_prompt.starts_with("acoustic groove;"));
        assert!(a.style_prompt.contains("bass, piano, pads"));
        assert_eq!(a.style_prompt.matches("pads").count(), 1);
    }

    #[test]
    fn empty_selection_does_not_request_generation() {
        assert!(Arrangement::build(&[], "ambient").is_none());
    }
}
