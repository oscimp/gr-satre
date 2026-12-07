# SATRE HiRate data: Status of Frame Fields

Every example below is a real frame from **SP01** (code 3, modem serial 262), decoded with `decode.py` from the captures made with ``search_peak.m`` found in ``../one_way_analysis_TUDAT``.

Legend used in the tables: **known** = checked against BIPM data or obvious from the data; **guess** = consistent
with the data but not proven; **unknown** = no idea yet.

## 1. Going from the .mat files to plain bits

- `phaseval[:, 3]` holds one phase per 4 ms code period, one data bit per period = 250 bits per second.
- `search_peak.m` restarts its time axis at every chunk (38 periods = 0.152 s), which adds a phase step of
  +2π·df·0.152 s per chunk. `decode.py` subtracts it, then a Costas loop turns phases into bits.
- The loop cannot tell which of the two phases is "1", so a whole frame may come out inverted. We compare to the expected format and invert if needed (section 2).

## 2. One frame = 250 bits = 1 second

Example of a frame as it comes out of the Costas loop:

```
bits   0- 49  1111111111 1111111111 0000000000 0000000000 0000000000
bits  50- 99  0010001101 1101110001 1111000111 0010100111 0110100111
bits 100-149  0000100010 1000100000 0111010011 1010110000 0101001110
bits 150-199  1001001111 1010001101 0011001100 1110110110 1011010011
bits 200-249  1100100001 0011100000 0101010101 1000111111 1000011011
```

Cut into its three parts:

| Bits | Content | This example | Status |
|---|---|---|---|
| 0–19 | 20 identical bits "R" | `11111111111111111111` | **unknown** (changes from second to second; not parity, not a counter) |
| 20–49 | 30 identical bits | `000000000000000000000000000000` | **known**: always zero when sent; if they arrive as ones the whole frame is inverted |
| 50–249 | 200 bits = 25 bytes, whitened | (below) | **known** |

Here bits 20–49 are zeros, so the frame is not inverted.

## 3. De-whitening and CRC

The 200 bits were XORed with a fixed pseudo-random sequence made by a 9-bit shift register:
new bit = bit[-1] xor bit[-3] xor bit[-4] xor bit[-9], starting with `111000010`. XOR again to undo it:

```
received   50- 99  0010001101 1101110001 1111000111 0010100111 0110100111
whitening  50- 99  1110000101 1100010000 1110110111 1001111010 1000011010
plain      50- 99  1100001000 0001100001 0001110000 1011011101 1110111101

received  100-149  0000100010 1000100000 0111010011 1010110000 0101001110
whitening 100-149  1010001000 1001010100 1010011101 1100110100 0110000000
plain     100-149  1010101010 0001110100 1101001110 0110000100 0011001110

received  150-199  1001001111 1010001101 0011001100 1110110110 1011010011
whitening 150-199  1001001000 1101110000 1100100101 1010100110 1011010011
plain     150-199  0000000111 0111111101 1111101001 0100010000 0000000000

received  200-249  1100100001 0011100000 0101010101 1000111111 1000011011
whitening 200-249  1100100001 0011100000 0101010101 1000001100 0111010101
plain     200-249  0000000000 0000000000 0000000000 0000110011 1111001110

```

Plain bits grouped by 8 where the first bit is the most significant, gives us 25 bytes:

```
C2 06 11 C2 DD EF 6A A1 D3 4E 61 0C E0 1D FD FA 51 00 00 00 00 00 00 CF CE
```

Bytes 0–22 are the message. Bytes 23–24 (`CF CE`) are the **CRC-16/CCITT-FALSE** of bytes 0–22
(polynomial 0x1021, start value 0xFFFF, no reflection, no final XOR), big-endian. If it does not match, the frame
is thrown away.

Numbers inside the message are **little-endian** so the first byte is the least significant.

## 4. Message types

Byte 0 is the message type. Bytes 0–2 always have the same meaning:

| Byte | Field | Status |
|---|---|---|
| 0 | message type (C2, C3, C4, C6, CD, CE, CF, or 00 for an all-zero frame) | **known** |
| 1 | low byte of the modem serial number (SP01: 262 = 0x106 → 0x06) | **known** (matches BIPM file headers) |
| 2 | high half: receive channel (1 = main, 2, 3…); low half: varies per station (SP01: 1 or 9) | channel **known**, low half **unknown** |

### 4.1 C2 with a measurement

| Bytes | Bits | Hex | Field | Value |
|---|---|---|---|---|
| 0 | `11000010` | `C2` | message type | 0xC2 |
| 1 | `00000110` | `06` | serial number, low byte | 6 → SP01 (serial 262 = 0x106) |
| 2 | `00010001` | `11` | channel byte | 0x11: receive channel 1, low half 1 (meaning unknown) |
| 3–6 | `11000010 11011101 11101111 01101010` | `C2 DD EF 6A` | station clock, Unix time (u32) | 1794104770 = 2026-11-08 02:26:10 UTC — **known** |
| 7–11 | `10100001 11010011 01001110 01100001 00001100` | `A1 D3 4E 61 0C` | **TIC reading, 5 ps units (u40)** | 53172163489 × 5 ps = **0.265860817445 s** — **known** (matches BIPM TW to < 0.4 ns) |
| 12–14 | `11100000 00011101 11111101` | `E0 1D FD` | x | `e01dfd` (s24 = -188960), constant per station — **unknown** |
| 15–17 | `11111010 01010001 00000000` | `FA 51 00` | a (s24) | 20986 — **unknown** (slowly varying, similar on all stations) |
| 18–20 | `00000000 00000000 00000000` | `00 00 00` | b (s24) | 0 — **unknown** (noisy, ±few thousand on other stations) |
| 21–22 | `00000000 00000000` | `00 00` | spare | 0 |
| 23–24 | `11001111 11001110` | `CF CE` | CRC-16/CCITT-FALSE of bytes 0–22 | 0xCFCE |

- The TIC is the time between the station's own 1PPS and the arrival of the code of the station it is measuring
  (which station: see the C3 message on the **same channel byte**). It is the TW field of the BIPM files.
- It is refreshed every 5 s and the time stamp (bytes 3–6) is then a multiple of 5 s. The same value is repeated
  until the next update.
- Main channel (0x1_) matches BIPM to ~0.2 ns; the second channel (0x2_) is offset by 4–11 ns (different receiver delay).

### 4.2 C2 without a measurement

Same layout, TIC = 0 means "nothing measured right now":

| Bytes | Bits | Hex | Field | Value |
|---|---|---|---|---|
| 0 | `11000010` | `C2` | message type | 0xC2 |
| 1 | `00000110` | `06` | serial number, low byte | 6 → SP01 (serial 262 = 0x106) |
| 2 | `00010001` | `11` | channel byte | 0x11: receive channel 1, low half 1 (meaning unknown) |
| 3–6 | `01111001 10111100 11101111 01101010` | `79 BC EF 6A` | station clock, Unix time | 2026-11-08 00:04:09 UTC — **known** |
| 7–11 | `00000000 00000000 00000000 00000000 00000000` | `00 00 00 00 00` | TIC | 0 = no measurement |
| 12–14 | `11100000 00011101 11111101` | `E0 1D FD` | x | `e01dfd` — **unknown**, present even without a measurement |
| 15–22 | `00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000` | `00 00 00 00 00 00 00 00` | a, b, spare | all zero |
| 23–24 | `11010000 10011011` | `D0 9B` | CRC-16/CCITT-FALSE of bytes 0–22 | 0xD09B |

### 4.3 C3: which station is being measured

Always: bytes 3–6 = station clock, byte 10 = 0x60 + own code, byte 11 = 0x60 + code being measured.
Byte 7 takes four values; the rest of the message depends on it. The guess is that it is a tracking state
(00 nothing, 04 / 14 acquiring, 24 locked and measuring).

**byte 7 = 0x24 (measuring)**

| Bytes | Bits | Hex | Field | Value |
|---|---|---|---|---|
| 0 | `11000011` | `C3` | message type | 0xC3 |
| 1 | `00000110` | `06` | serial number, low byte | 6 → SP01 (serial 262 = 0x106) |
| 2 | `00010001` | `11` | channel byte | 0x11: receive channel 1, low half 1 (meaning unknown) |
| 3–6 | `10001001 10010100 11110100 01101010` | `89 94 F4 6A` | station clock | 2026-11-11 16:15:05 UTC — **known** |
| 7 | `00100100` | `24` | state | 0x24 — **guess** (tracking state) |
| 8–9 | `00001000 00001000` | `08 08` | counters | 8, 8 — **unknown** (with 0x24 they count up about every 10 s) |
| 10 | `01100011` | `63` | own code | 0x63 → code 3 — **known** |
| 11 | `01100001` | `61` | code measured | 0x61 → code 1 — **known** |
| 12–14 | `01100111 11011010 11111111` | `67 DA FF` | s24 | -9625 — **unknown** |
| 15–17 | `11100001 01011000 10000101` | `E1 58 85` | u24 | 8739041 — **unknown** (slowly varying, zero in state 0x00) |
| 18–19 | `00000000 00000000` | `00 00` | spare | 0 |
| 20–21 | `11010110 00000010` | `D6 02` | serial of the station measured (u16) | 726 → NPL02 — **known** |
| 22 | `00000000` | `00` | spare | 0 |
| 23–24 | `10101010 11110110` | `AA F6` | CRC-16/CCITT-FALSE of bytes 0–22 | 0xAAF6 |

**byte 7 = 0x14**

| Bytes | Bits | Hex | Field | Value |
|---|---|---|---|---|
| 0 | `11000011` | `C3` | message type | 0xC3 |
| 1 | `00000110` | `06` | serial number, low byte | 6 → SP01 (serial 262 = 0x106) |
| 2 | `00010001` | `11` | channel byte | 0x11: receive channel 1, low half 1 (meaning unknown) |
| 3–6 | `01001001 11110111 11101111 01101010` | `49 F7 EF 6A` | station clock | 2026-11-08 04:15:05 UTC — **known** |
| 7 | `00010100` | `14` | state | 0x14 — **guess** (tracking state) |
| 8–9 | `00000100 00000010` | `04 02` | counters | 4, 2 — **unknown** (with 0x24 they count up about every 10 s) |
| 10 | `01100011` | `63` | own code | 0x63 → code 3 — **known** |
| 11 | `01100001` | `61` | code measured | 0x61 → code 1 — **known** |
| 12–14 | `01101111 11011010 11111111` | `6F DA FF` | s24 | -9617 — **unknown** |
| 15–17 | `11001011 01010111 10001011` | `CB 57 8B` | u24 | 9131979 — **unknown** (slowly varying, zero in state 0x00) |
| 18–19 | `00000000 00000000` | `00 00` | spare | 0 |
| 20–21 | `11010110 00000010` | `D6 02` | serial of the station measured (u16) | 726 → NPL02 — **known for 0x24**, other states: sometimes 0 or own serial |
| 22 | `00000000` | `00` | spare | 0 |
| 23–24 | `00101011 11011100` | `2B DC` | CRC-16/CCITT-FALSE of bytes 0–22 | 0x2BDC |

**byte 7 = 0x04**

| Bytes | Bits | Hex | Field | Value |
|---|---|---|---|---|
| 0 | `11000011` | `C3` | message type | 0xC3 |
| 1 | `00000110` | `06` | serial number, low byte | 6 → SP01 (serial 262 = 0x106) |
| 2 | `00100001` | `21` | channel byte | 0x21: receive channel 2, low half 1 (meaning unknown) |
| 3–6 | `01100110 01100110 11110000 01101010` | `66 66 F0 6A` | station clock | 2026-11-08 12:09:10 UTC — **known** |
| 7 | `00000100` | `04` | state | 0x04 — **guess** (tracking state) |
| 8–9 | `00000000 00101010` | `00 2A` | counters | 0, 42 — **unknown** (with 0x24 they count up about every 10 s) |
| 10 | `01100011` | `63` | own code | 0x63 → code 3 — **known** |
| 11 | `01100011` | `63` | code measured | 0x63 → code 3 — **known** |
| 12–14 | `10000110 11001100 11111111` | `86 CC FF` | s24 | -13178 — **unknown** |
| 15–17 | `00001001 00011001 10101001` | `09 19 A9` | u24 | 11081993 — **unknown** (slowly varying, zero in state 0x00) |
| 18–19 | `00000000 00000000` | `00 00` | spare | 0 |
| 20–21 | `00000110 00000001` | `06 01` | serial of the station measured (u16) | 262 → SP01 — **known for 0x24**, other states: sometimes 0 or own serial |
| 22 | `00000000` | `00` | spare | 0 |
| 23–24 | `00010011 01100011` | `13 63` | CRC-16/CCITT-FALSE of bytes 0–22 | 0x1363 |

**byte 7 = 0x00**

| Bytes | Bits | Hex | Field | Value |
|---|---|---|---|---|
| 0 | `11000011` | `C3` | message type | 0xC3 |
| 1 | `00000110` | `06` | serial number, low byte | 6 → SP01 (serial 262 = 0x106) |
| 2 | `00010001` | `11` | channel byte | 0x11: receive channel 1, low half 1 (meaning unknown) |
| 3–6 | `00001110 10111111 11101111 01101010` | `0E BF EF 6A` | station clock | 2026-11-08 00:15:10 UTC — **known** |
| 7 | `00000000` | `00` | state | 0x00 — **guess** (tracking state) |
| 8–9 | `00000000 00000000` | `00 00` | counters | 0, 0 — **unknown** (with 0x24 they count up about every 10 s) |
| 10 | `01100011` | `63` | own code | 0x63 → code 3 — **known** |
| 11 | `01100001` | `61` | code measured | 0x61 → code 1 — **known** |
| 12–14 | `01011011 11011010 11111111` | `5B DA FF` | s24 | -9637 — **unknown** |
| 15–17 | `00000000 00000000 00000000` | `00 00 00` | u24 | 0 — **unknown** (slowly varying, zero in state 0x00) |
| 18–19 | `00000000 00000000` | `00 00` | spare | 0 |
| 20–21 | `00000000 00000000` | `00 00` | serial of the station measured (u16) | 0 — **known for 0x24**, other states: sometimes 0 or own serial |
| 22 | `00000000` | `00` | spare | 0 |
| 23–24 | `10100111 10110011` | `A7 B3` | CRC-16/CCITT-FALSE of bytes 0–22 | 0xA7B3 |

### 4.4 C4


| Bytes | Bits | Hex | Field | Value |
|---|---|---|---|---|
| 0 | `11000100` | `C4` | message type | 0xC4 |
| 1 | `00000110` | `06` | serial number, low byte | 6 → SP01 (serial 262 = 0x106) |
| 2 | `00100001` | `21` | channel byte | 0x21: receive channel 2, low half 1 (meaning unknown) |
| 3–4 | `01001111 00000000` | `4F 00` | serial of the station measured (u16) | 79 → IT02 — **known** |
| 5–9 | `00000000 00000000 00000000 00000000 00000000` | `00 00 00 00 00` | spare | 0 |
| 10–12 | `11001111 11110110 11111110` | `CF F6 FE` | frequency value, Hz (s24) | -67889 — **guess**: SP01's TX offset (−17889) − 50000; VSL01 sends +8944 = its own offset |
| 13–16 | `00100010 11000101 11101111 01101010` | `22 C5 EF 6A` | station clock | 2026-11-08 00:41:06 UTC — **known** |
| 17–19 | `00000000 00000000 00000000` | `00 00 00` | spare | 0 |
| 20 | `01001011` | `4B` | constant | 75 (0x4B) on every station — **unknown** |
| 21–22 | `00000000 00000000` | `00 00` | spare | 0 |
| 23–24 | `00100010 11111111` | `22 FF` | CRC-16/CCITT-FALSE of bytes 0–22 | 0x22FF |

### 4.5 C6, CD, CE, CF and the all-zero frame — not decoded yet

**C6**: sent by every station every 20–40 s. bytes 11–22 vary slowly. **unknown**

```
bytes: C6 06 21 00 00 00 00 00 00 00 00 6E 57 2E 00 2A 03 08 08 30 43 66 00
bits : 11000110 00000110 00100001 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 01101110 01010111 00101110 00000000 00101010 00000011 00001000 00001000 00110000 01000011 01100110 00000000
```

**CD**: bytes 3–6 are a signed number (often 0; SP01 sent −10485 on 12 Oct). **unknown**

```
bytes: CD 06 11 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00
bits : 11001101 00000110 00010001 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000
```

**CE**: almost the same content each time for a station (a few bytes differ between channels); may be configuration or position. **unknown**

```
bytes: CE 06 21 96 16 65 04 F6 00 D0 39 68 38 04 92 00 00 00 00 00 00 00 00
bits : 11001110 00000110 00100001 10010110 00010110 01100101 00000100 11110110 00000000 11010000 00111001 01101000 00111000 00000100 10010010 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000
```

**CF**: always followed by an all-zero frame in the next second. **unknown**

```
bytes: CF 06 11 A2 00 00 80 37 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00
bits : 11001111 00000110 00010001 10100010 00000000 00000000 10000000 00110111 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000
```

**00**: every byte zero (valid CRC). Comes right after CF. **unknown**

```
bytes: 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00
bits : 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000
```

## 5. How the messages follow each other

- Each second carries one message. Channel 1 and channel 2 alternate from one second to the next.
- C2 (clock / measurement) is the most frequent; C3 comes about every 4 s per channel; the others (C4, C6, CD,
  CE, CF + all-zero frame) come once in a while and are often sent two or three times in a row.
- The pattern repeats roughly every 40 s.

## 6. Summary of what is known

| What | Where | Status |
|---|---|---|
| frame start, polarity | bits 0–49 | known (bits 0–19 content unknown) |
| whitening | 9-bit LFSR, seed 111000010 | known |
| CRC | CRC-16/CCITT-FALSE over bytes 0–22 | known |
| message type, serial, receive channel | bytes 0–2 | known (low half of byte 2 unknown) |
| station clock (Unix time) | C2 / C3 bytes 3–6, C4 bytes 13–16 | known |
| TIC reading (5 ps units) | C2 bytes 7–11 | known, matches BIPM TW |
| station measured | C3 bytes 10–11, 20–21 (state 0x24); C4 bytes 3–4 | known |
| x, a, b | C2 bytes 12–20 | unknown |
| state, counters, s24, u24 | C3 bytes 7–9, 12–17 | guess / unknown |
| frequency value | C4 bytes 10–12 | guess |
| C6, CD, CE, CF, 00 | whole message | unknown |

