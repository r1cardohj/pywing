#pragma once

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <string>

namespace pywing::ui {

inline bool utf8_continuation(unsigned char ch) { return (ch & 0xC0) == 0x80; }

inline size_t snap_utf8_boundary(const std::string& text, size_t offset) {
  offset = std::min(offset, text.size());
  while (offset > 0 && offset < text.size() &&
         utf8_continuation(static_cast<unsigned char>(text[offset]))) {
    --offset;
  }
  return offset;
}

inline size_t utf8_char_length(unsigned char lead) {
  if (lead < 0x80) return 1;
  if ((lead & 0xE0) == 0xC0) return 2;
  if ((lead & 0xF0) == 0xE0) return 3;
  if ((lead & 0xF8) == 0xF0) return 4;
  return 1;
}

inline size_t utf8_to_utf16_offset(const std::string& text, size_t byte_offset) {
  byte_offset = snap_utf8_boundary(text, byte_offset);
  size_t index = 0;
  size_t units = 0;
  while (index < byte_offset) {
    size_t length = utf8_char_length(static_cast<unsigned char>(text[index]));
    if (index + length > byte_offset) break;
    uint32_t codepoint = static_cast<unsigned char>(text[index]) & 0xFF;
    if (length == 2) {
      codepoint = ((static_cast<unsigned char>(text[index]) & 0x1F) << 6) |
                  (static_cast<unsigned char>(text[index + 1]) & 0x3F);
    } else if (length == 3) {
      codepoint = ((static_cast<unsigned char>(text[index]) & 0x0F) << 12) |
                  ((static_cast<unsigned char>(text[index + 1]) & 0x3F) << 6) |
                  (static_cast<unsigned char>(text[index + 2]) & 0x3F);
    } else if (length == 4) {
      codepoint = ((static_cast<unsigned char>(text[index]) & 0x07) << 18) |
                  ((static_cast<unsigned char>(text[index + 1]) & 0x3F) << 12) |
                  ((static_cast<unsigned char>(text[index + 2]) & 0x3F) << 6) |
                  (static_cast<unsigned char>(text[index + 3]) & 0x3F);
    }
    units += codepoint >= 0x10000 ? 2 : 1;
    index += length;
  }
  return units;
}

inline size_t utf16_to_utf8_offset(const std::string& text, size_t utf16_offset) {
  size_t index = 0;
  size_t units = 0;
  while (index < text.size() && units < utf16_offset) {
    size_t length = utf8_char_length(static_cast<unsigned char>(text[index]));
    if (index + length > text.size()) length = 1;
    size_t char_units = length == 4 ? 2 : 1;
    if (units + char_units > utf16_offset) break;
    units += char_units;
    index += length;
  }
  return index;
}

}  // namespace pywing::ui
