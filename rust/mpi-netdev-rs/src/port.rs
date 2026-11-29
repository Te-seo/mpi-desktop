use num_bigint::BigUint;

fn python_space(c: char) -> bool {
    c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c)
}

/// Split at the same line boundaries as Python str.splitlines(). A CRLF
/// contributes an extra empty row here, which has no interface or counters.
fn interface_fields(text: &str) -> impl Iterator<Item = (&str, &str)> {
    text.split([
        '\n', '\r', '\x0b', '\x0c', '\x1c', '\x1d', '\x1e', '\u{85}', '\u{2028}', '\u{2029}',
    ])
    .filter_map(|line| {
        let (iface, fields) = line.split_once(':')?;
        if iface.trim_matches(python_space) == "lo" {
            return None;
        }
        let mut fields = fields.split(python_space).filter(|field| !field.is_empty());
        Some((fields.next()?, fields.nth(7)?))
    })
}

pub fn sum_counters<E>(
    text: &str,
    parse: impl Fn(&str) -> Result<Option<BigUint>, E>,
) -> Result<Option<(BigUint, BigUint)>, E> {
    let mut totals = None;
    for (rx, tx) in interface_fields(text) {
        if let Some(rx) = parse(rx)?
            && let Some(tx) = parse(tx)?
        {
            let (rx_total, tx_total) = totals.get_or_insert_with(Default::default);
            *rx_total += rx;
            *tx_total += tx;
        }
    }
    Ok(totals)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::convert::Infallible;

    fn sum(text: &str) -> Option<(BigUint, BigUint)> {
        let Ok(totals) = sum_counters(text, |s| Ok::<_, Infallible>(s.parse::<BigUint>().ok()));
        totals
    }

    #[test]
    fn keeps_zero_and_skips_the_entire_partial_record() {
        assert_eq!(sum("lo: 1 0 0 0 0 0 0 0 2\nshort: 9"), None);
        assert_eq!(
            sum("a: 0 0 0 0 0 0 0 0 0\rb: 42 0 0 0 0 0 0 0 bad"),
            Some(Default::default())
        );
    }

    #[test]
    fn accumulates_across_interfaces_without_wrapping() {
        let max = u64::MAX;
        let text = format!("a: {max} 0 0 0 0 0 0 0 2\u{85}b: 1 0 0 0 0 0 0 0\u{1f}3");
        assert_eq!(sum(&text), Some((BigUint::from(max) + 1u8, 5u8.into())));
    }
}
