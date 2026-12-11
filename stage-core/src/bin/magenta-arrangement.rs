use magenta_stage_core::arrangement::{Arrangement, Instrument};

fn main() -> Result<(), &'static str> {
    let mut args = std::env::args().skip(1);
    let style = args.next().ok_or("missing style")?;
    let instruments: Vec<_> = args
        .map(|name| match name.as_str() {
            "bass" => Ok(Instrument::Bass),
            "drums" => Ok(Instrument::Drums),
            "piano" => Ok(Instrument::Piano),
            "organ" => Ok(Instrument::Organ),
            "guitar" => Ok(Instrument::Guitar),
            "pads" => Ok(Instrument::Pads),
            "strings" => Ok(Instrument::Strings),
            "other" => Ok(Instrument::Other),
            _ => Err("unknown instrument"),
        })
        .collect::<Result<_, _>>()?;
    let result = Arrangement::build(&instruments, &style).ok_or("select instruments")?;
    println!("{}\n{}", result.target_role, result.style_prompt);
    Ok(())
}
