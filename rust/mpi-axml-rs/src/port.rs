//! Decode only the chunks needed to resolve an Android application label.
#![forbid(unsafe_code)]

use std::borrow::Cow;

fn le16(b: &[u8], p: usize) -> Option<u16> {
    Some(u16::from_le_bytes(b.get(p..p + 2)?.try_into().ok()?))
}

fn le32(b: &[u8], p: usize) -> Option<u32> {
    Some(u32::from_le_bytes(b.get(p..p + 4)?.try_into().ok()?))
}

struct Chunk {
    pos: usize,
    kind: u16,
    header: usize,
    size: usize,
}

fn chunks(data: &[u8], start: usize, end: usize) -> impl Iterator<Item = Chunk> + '_ {
    let mut pos = start;
    std::iter::from_fn(move || {
        if pos.checked_add(8)? > end {
            return None;
        }
        let size = le32(data, pos + 4)? as usize;
        if size < 8 {
            return None;
        }
        let chunk = Chunk {
            pos,
            kind: le16(data, pos)?,
            header: le16(data, pos + 2)? as usize,
            size,
        };
        pos = pos.checked_add(size)?;
        Some(chunk)
    })
}

struct Pool<'a> {
    bytes: &'a [u8],
    count: u32,
    offsets: usize,
    strings: usize,
    utf8: bool,
}

fn utf8_length(data: &[u8], pos: usize) -> Option<(usize, usize)> {
    let first = *data.get(pos)?;
    if first < 128 {
        return Some((first.into(), pos + 1));
    }
    Some((
        ((first as usize & 127) << 8) | *data.get(pos + 1)? as usize,
        pos + 2,
    ))
}

impl<'a> Pool<'a> {
    fn read(data: &'a [u8], pos: usize) -> Option<Self> {
        // The reference reads five u32 fields, including the unused style offset.
        data.get(pos..pos + 28)?;
        Some(Self {
            bytes: data,
            count: le32(data, pos + 8)?,
            offsets: pos + 28,
            strings: pos + le32(data, pos + 20)? as usize,
            utf8: le32(data, pos + 16)? & 256 != 0,
        })
    }

    fn get(&self, index: u32) -> Option<Cow<'a, str>> {
        if index >= self.count {
            return None;
        }
        // A broken entry in an otherwise usable pool represents an empty string.
        Some(self.decode(index).unwrap_or(Cow::Borrowed("")))
    }

    fn decode(&self, index: u32) -> Option<Cow<'a, str>> {
        let pos = self.strings + le32(self.bytes, self.offsets + index as usize * 4)? as usize;
        if self.utf8 {
            let (_, next) = utf8_length(self.bytes, pos)?;
            let (size, start) = utf8_length(self.bytes, next)?;
            let end = (start + size).min(self.bytes.len());
            return Some(String::from_utf8_lossy(self.bytes.get(start..end)?));
        }
        let first = le16(self.bytes, pos)? as usize;
        let (count, start) = if first & 0x8000 == 0 {
            (first, pos + 2)
        } else {
            (
                ((first & 0x7fff) << 16) | le16(self.bytes, pos + 2)? as usize,
                pos + 4,
            )
        };
        let raw = self
            .bytes
            .get(start..(start + count * 2).min(self.bytes.len()))?;
        let (words, remainder) = raw.as_chunks::<2>();
        let odd = !remainder.is_empty();
        let mut text = String::new();
        let mut high = None;
        for unit in words.iter().copied().map(u16::from_le_bytes) {
            if let Some(lead) = high.take() {
                if (0xdc00..=0xdfff).contains(&unit) {
                    let code = 0x10000 + ((lead as u32 - 0xd800) << 10) + unit as u32 - 0xdc00;
                    text.push(char::from_u32(code).unwrap_or(char::REPLACEMENT_CHARACTER));
                    continue;
                }
                text.push(char::REPLACEMENT_CHARACTER);
            }
            if (0xd800..=0xdbff).contains(&unit) {
                high = Some(unit);
            } else {
                text.push(char::from_u32(unit as u32).unwrap_or(char::REPLACEMENT_CHARACTER));
            }
        }
        // CPython treats a trailing high surrogate plus a partial word as one decoding error.
        if high.is_some() || odd {
            text.push(char::REPLACEMENT_CHARACTER);
        }
        Some(Cow::Owned(text))
    }
}

#[derive(Debug, PartialEq)]
pub enum Label {
    Text(String),
    Reference(u32),
}

pub fn parse_application_label(data: &[u8]) -> Option<Label> {
    if data.len() < 8 || le16(data, 0)? != 3 {
        return None;
    }
    let header = le16(data, 2)? as usize;
    let mut pool = None;
    let mut resource_map: &[u8] = &[];
    for chunk in chunks(data, if header == 0 { 8 } else { header }, data.len()) {
        match chunk.kind {
            1 if pool.is_none() => pool = Pool::read(data, chunk.pos),
            0x180 => {
                let start = chunk.pos + chunk.header;
                resource_map = chunk
                    .size
                    .checked_sub(chunk.header)
                    .and_then(|size| data.get(start..start + size / 4 * 4))
                    .unwrap_or_default();
            }
            0x102 => {
                let Some(pool) = pool.as_ref() else { continue };
                let base = chunk.pos + chunk.header;
                if data.get(base..base + 14).is_none() {
                    continue;
                }
                if pool.get(le32(data, base + 4)?).as_deref() != Some("application") {
                    continue;
                }
                let start = base + le16(data, base + 8)? as usize;
                let stride = le16(data, base + 10)? as usize;
                for idx in 0..le16(data, base + 12)? as usize {
                    let attr = start + idx * stride;
                    data.get(attr..attr + 20)?;
                    let ns = le32(data, attr)?;
                    let name = le32(data, attr + 4)?;
                    let by_name = || {
                        pool.get(name).as_deref() == Some("label")
                            && matches!(
                                pool.get(ns).as_deref(),
                                None | Some("http://schemas.android.com/apk/res/android")
                            )
                    };
                    if le32(resource_map, name as usize * 4) != Some(0x01010001) && !by_name() {
                        continue;
                    }
                    let value = le32(data, attr + 16)?;
                    let raw = le32(data, attr + 8)?;
                    return match data[attr + 15] {
                        1 => Some(Label::Reference(value)),
                        3 => pool.get(value).map(|text| Label::Text(text.into_owned())),
                        _ if raw != u32::MAX => {
                            pool.get(raw).map(|text| Label::Text(text.into_owned()))
                        }
                        _ => None,
                    };
                }
                return None;
            }
            _ => {}
        }
    }
    None
}

fn entry_offset(bytes: &[u8], start: usize, count: u32, index: u16, flags: u8) -> Option<usize> {
    if flags & 1 != 0 {
        for i in 0..count as usize {
            let p = start + i * 4;
            let offset = le16(bytes, p + 2)?;
            if le16(bytes, p)? == index {
                return Some(offset as usize * 4);
            }
        }
        return None;
    }
    if u32::from(index) >= count {
        return None;
    }
    if flags & 2 != 0 {
        let offset = le16(bytes, start + index as usize * 2)?;
        return (offset != u16::MAX).then_some(offset as usize * 4);
    }
    let offset = le32(bytes, start + index as usize * 4)?;
    (offset != u32::MAX).then_some(offset as usize)
}

fn candidate(bytes: &[u8], chunk: &Chunk, id: u32, pool: &Pool<'_>) -> Option<(u8, Label)> {
    let p = chunk.pos;
    if *bytes.get(p + 8)? != ((id >> 16) & 255) as u8 {
        return None;
    }
    let config_size = le32(bytes, p + 20)?;
    let off = entry_offset(
        bytes,
        p + chunk.header,
        le32(bytes, p + 12)?,
        id as u16,
        *bytes.get(p + 9)?,
    )?;
    let entry = p + le32(bytes, p + 16)? as usize + off;
    let size = le16(bytes, entry)? as usize;
    let flags = le16(bytes, entry + 2)?;
    let (kind, value) = if flags & 8 != 0 {
        ((flags >> 8) as u8, le32(bytes, entry + 4)?)
    } else {
        if flags & 1 != 0 {
            return None;
        }
        let val = entry + size;
        (*bytes.get(val + 3)?, le32(bytes, val + 4)?)
    };
    let label = match kind {
        3 => Label::Text(pool.get(value)?.into_owned()),
        1 if value != 0 => Label::Reference(value),
        _ => return None,
    };
    let language = bytes.get(p + 28..p + 30);
    let score = if config_size < 12 || language == Some(b"\0\0") {
        100
    } else if language == Some(b"en") {
        50
    } else {
        10
    };
    Some((score, label))
}

fn lookup(bytes: &[u8], packages: &[Chunk], id: u32, pool: &Pool<'_>) -> Option<Label> {
    for pkg in packages {
        if le32(bytes, pkg.pos + 8).map(|v| v & 255) != Some(id >> 24) {
            continue;
        }
        let end = (pkg.pos + pkg.size).min(bytes.len());
        let mut best = None;
        for chunk in chunks(bytes, pkg.pos + pkg.header, end).filter(|c| c.kind == 0x201) {
            if let Some((score, value)) = candidate(bytes, &chunk, id, pool)
                && best.as_ref().is_none_or(|(previous, _)| score > *previous)
            {
                best = Some((score, value));
            }
        }
        if let Some((_, label)) = best {
            return Some(label);
        }
    }
    None
}

// The caller has already tested truthiness of the original (arbitrary precision) ID.
// Only the low 32 bits select the package, type and entry.
pub fn resolve_resource_string(bytes: &[u8], id: u32) -> Option<String> {
    if bytes.len() < 12 || le16(bytes, 0)? != 2 {
        return None;
    }
    let header = le16(bytes, 2)? as usize;
    let mut pool = None;
    let mut packages = Vec::new();
    for chunk in chunks(bytes, if header == 0 { 12 } else { header }, bytes.len()) {
        match chunk.kind {
            1 if pool.is_none() => pool = Pool::read(bytes, chunk.pos),
            0x200 => packages.push(chunk),
            _ => {}
        }
    }
    let pool = pool?;
    let mut current = id;
    for _ in 0..8 {
        match lookup(bytes, &packages, current, &pool)? {
            Label::Text(text) => return Some(text),
            Label::Reference(next) => current = next,
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn offsets_preserve_missing_entries_and_sparse_indices() {
        assert_eq!(entry_offset(&[255, 255], 0, 1, 0, 2), None);
        assert_eq!(entry_offset(&[5, 0, 2, 0], 0, 1, 5, 1), Some(8));
        assert_eq!(entry_offset(&[5, 0, 2, 0], 0, 1, 4, 1), None);
        assert_eq!(entry_offset(&[255; 4], 0, 1, 0, 0), None);
    }

    #[test]
    fn utf16_clipped_at_partial_surrogate_matches_python_replacement() {
        let data = [0, 0, 0, 0, 2, 0, 0x00, 0xd8, 0x41];
        let pool = Pool {
            bytes: &data,
            count: 1,
            offsets: 0,
            strings: 4,
            utf8: false,
        };
        assert_eq!(pool.get(0).as_deref(), Some("\u{fffd}"));
        assert_eq!(pool.get(1), None);
    }

    #[test]
    fn empty_inputs_have_no_label() {
        assert_eq!(parse_application_label(&[]), None);
        assert_eq!(resolve_resource_string(&[], 0x7f010000), None);
    }
}
