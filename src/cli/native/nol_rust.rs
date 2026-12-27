// Native finite binary64 arithmetic for the pinned NOL demo expressions.
// Protocol: OP value_bits operand_bits -> sixteen lowercase hex result bits.
fn run(args: Vec<String>) -> Result<u64, &'static str> {
    if args.len() != 4 || args[2].len() != 16 || args[3].len() != 16 {
        return Err("invalid protocol");
    }
    let value = f64::from_bits(u64::from_str_radix(&args[2], 16).map_err(|_| "invalid value")?);
    let operand = f64::from_bits(u64::from_str_radix(&args[3], 16).map_err(|_| "invalid operand")?);
    if !value.is_finite() || !operand.is_finite() { return Err("non-finite input"); }
    let result = match args[1].as_str() {
        "+" => value + operand,
        "*" => value * operand,
        _ => return Err("unsupported operation"),
    };
    if !result.is_finite() { return Err("non-finite result"); }
    Ok(result.to_bits())
}
fn main() {
    match run(std::env::args().collect()) {
        Ok(bits) => println!("{:016x}", bits),
        Err(err) => { eprintln!("{}", err); std::process::exit(1); }
    }
}
