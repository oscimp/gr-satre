"""
SATRE HiRate decoder for .mat.gz files (made by search_peak.m)

usage:   python decode.py <file_name>.mat.gz           short output: station, target, time, TIC
         python decode.py <file_name>.mat.gz --full    every decoded message with all its fields
         python decode.py --dir <dir_path>             same, for every .mat.gz file in the directory
         python decode.py --dir <dir_path> --full

Contents of the .mat file
  phaseval[p, c]  phase (radians) of the correlation peak of code c in code period p
  df[i]           carrier frequency (Hz) that search_peak.m used for station dfstation[i]
  dfstation[i]    code number + 1 of that station (999 = nothing found)
  fs              sample rate of the recording (10 MHz)

One code period lasts 4 ms and carries one data bit,
so phaseval holds 250 bits per second for every station.

Output: for every station, one line per decoded second:
        station name + the decoded data content
"""

import datetime
import glob
import gzip
import os
import sys
import numpy as np
import scipy.io

# Code number -> station name
STATION_NAMES = {0: 'OP01', 1: 'NPL02', 2: 'VSL01', 3: 'SP01',
                 4: 'PTB05', 5: 'OCA01', 6: 'IT01', 7: 'ROA01',
                 9: 'CH01', 10: 'PL01', 14: 'TIM01', 15: 'LTFB01',
                 17: 'IT02', 19: 'UME01', 22: 'TIM02', 24: 'PTB04'}

# Command line args: a file name or --dir <directory>, --full to get every decoded message
full = '--full' in sys.argv
if '--dir' in sys.argv:
    directory = sys.argv[sys.argv.index('--dir') + 1]

    # files are in unix time so sorted() puts them in chronological order
    files = sorted(glob.glob(os.path.join(directory, '*.mat.gz')))
else:
    files = [arg for arg in sys.argv[1:] if not arg.startswith('--')]

"""
    search_peak.m reads the recording in chunks of N = 1_600_000 samples, and each chunk
    starts 2*Nelems = 80 000 samples before the end of the previous one. So a new chunk
    starts every 1 520 000 samples = 0.152 s = 38 code periods.
    For every chunk it removes the carrier with a time axis that starts again at 0
    (line 107: t=[0:length(d)-1]'/fs). That makes the phase jump by +2*pi*df*0.152 s at
    every chunk. We take it out again here.
"""
CHUNK_SAMPLES = 1_600_000 - 80_000
PERIODS_PER_CHUNK = 38                               # 0.152 s / 4 ms

"""
  The 200 data bits of each frame are XORed with a fixed pseudo-random sequence
  (whitening) made by a 9-bit shift register where new bit = bit[-1] xor bit[-3] xor bit[-4] xor bit[-9]
"""
whitening = [1, 1, 1, 0, 0, 0, 0, 1, 0]               # first 9 bits of the sequence
while len(whitening) < 200:
    whitening.append(whitening[-1] ^ whitening[-3] ^ whitening[-4] ^ whitening[-9])

# CRC-16/CCITT-FALSE: polynomial 0x1021, start value 0xFFFF
def crc16(data_bytes):
    crc = 0xFFFF
    for byte in data_bytes:
        crc = crc ^ (byte << 8)
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc

def bits_to_bytes(bits):
    # Converts a list of bits to a list of bytes where the first bit is the MSB
    result = []
    for i in range(0, len(bits), 8):
        value = 0
        for bit in bits[i:i + 8]:
            value = value * 2 + bit
        result.append(value)
    return result

"""
    Field Parsing. Message contents are stored in litte endian.
    The first byte is the Least significant
"""

def unsigned(byte_list):
    value = 0
    for byte in reversed(byte_list):
        value = value * 256 + byte
    return value

def signed(byte_list):
    value = unsigned(byte_list)
    bits = 8 * len(byte_list)
    if value >= 2 ** (bits - 1):
        value -= 2 ** bits
    return value

def utc(seconds):
    # Converting UNIX timestamp to human readable UTC datetime 
    return datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')

def parse(data):
    msg_type = data[0]
    fields = []

    # Bytes 0-2 are the same in every message
    fields.append('type=%02X' % msg_type)                       # message type
    fields.append('serial_low_byte=%d' % data[1])               # low byte of the modem serial number
    fields.append('rx_channel=%d' % (data[2] >> 4))             # high half of byte 2: receive channel (1 = main)
    fields.append('ch_low=%d' % (data[2] & 0x0F))               # low half of byte 2: meaning unknown

    if msg_type == 0xC2:
        # Clock and measurement message
        fields.append('time=' + utc(unsigned(data[3:7])))       # bytes 3-6: station clock, Unix time
        tic = unsigned(data[7:12])                              # bytes 7-11: time-interval reading in 5 ps units
        if tic != 0:                                            # 0 means "no measurement in this message"
            fields.append('TIC=%.12f s' % (tic * 5e-12))
            fields.append('x=%s' % bytes(data[12:15]).hex())    # bytes 12-14: constant per station, meaning unknown
            fields.append('a=%d' % signed(data[15:18]))         # bytes 15-17: meaning unknown
            fields.append('b=%d' % signed(data[18:21]))         # bytes 18-20: meaning unknown

    elif msg_type == 0xC3:
        # Which station this receive channel is measuring
        fields.append('time=' + utc(unsigned(data[3:7])))       # bytes 3-6: station clock
        fields.append('own_code=%d' % (data[10] & 0x1F))        # byte 10: 0x60 + own code number
        fields.append('target_code=%d' % (data[11] & 0x1F))     # byte 11: 0x60 + code number being measured
        if data[7] == 0x24:
            fields.append('counter=%d,%d' % (data[8], data[9]))          # bytes 8-9: meaning unknown
            fields.append('target_serial=%d' % unsigned(data[20:22]))
        else:
            fields.append('bytes7_9=%s' % bytes(data[7:10]).hex())
            fields.append('bytes20_21=%d' % unsigned(data[20:22]))
        fields.append('s12_14=%d' % signed(data[12:15]))        # bytes 12-14: meaning unknown

    elif msg_type == 0xC4:
        fields.append('target_serial=%d' % unsigned(data[3:5]))  # bytes 3-4: serial of the station measured
        fields.append('freq_value=%d' % signed(data[10:13]))     # bytes 10-12: Hz, probably TX frequency setting (guess)
        fields.append('time=' + utc(unsigned(data[13:17])))      # bytes 13-16: station clock
        fields.append('byte20=%d' % data[20])                    # byte 20: always 75 (0x4B), meaning unknown

    else:
        fields.append('raw=%s' % bytes(data[3:23]).hex())        # message types not decoded yet

    return '  '.join(fields)

"""
    Main loop decoding every station containing data in the file
"""
# Short output. One entry (unix_time, station, target, TIC) per C2 message with a measurement
measurements = []

# Decoding every file
for file_name in files:
    if full:
        print('## File ' + os.path.basename(file_name))

    # Reading the .mat file
    mat = scipy.io.loadmat(gzip.open(file_name))
    phaseval = mat['phaseval']
    sample_rate = mat['fs'][0, 0]

    # matching the carrier frequency df to its code number
    carrier_of_code = {}
    for station_plus_1, freq in zip(mat['dfstation'][:, 0], mat['df'][:, 0]):
        if station_plus_1 != 999:
            carrier_of_code[int(station_plus_1) - 1] = freq

    CHUNK_SECONDS = CHUNK_SAMPLES / sample_rate          # 0.152 s

    for code_number in range(phaseval.shape[1]):
        if code_number not in carrier_of_code:
            continue
        name = STATION_NAMES.get(code_number, 'code%d' % code_number)
        phases = phaseval[:, code_number]

        # 1. Undoing the phase jump at every chunk
        jump = 2 * np.pi * carrier_of_code[code_number] * CHUNK_SECONDS
        corrected = []
        for p in range(len(phases)):
            chunk_number = p // PERIODS_PER_CHUNK
            corrected.append(phases[p] - jump * chunk_number)

        # 2. Decoding phases into bits (Costas loop)
        """
            Bits 1 and 0 are 180 degrees apart, while the residual carrier
            frequency causes the whole signal phase to slowly drift over time.
            We track this rotation with two variables:
              estimate   predicted phase angle of the current bit
              speed      how fast the phase angle drifts per 4 ms code period
        """
        estimate = corrected[0]

        # Estimate initial drift speed by doubling the angles (2j) maps 0 and 180 degrees
        # to the same point so bit flips don't cancel out the average then we halve
        steps = np.exp(2j * np.diff(corrected))
        speed = np.angle(np.mean(steps)) / 2

        bits = []
        for phase in corrected:
            # Angle between measured phase and our estimate, wrapped to -pi..+pi
            difference = np.angle(np.exp(1j * (phase - estimate)))

            if abs(difference) < np.pi / 2: # within 90 degrees -> bit 1
                bits.append(1)
                error = difference
            else: # outside of 90 degrees bit 0
                bits.append(0)
                error = np.angle(np.exp(1j * (difference - np.pi)))

            # Update drift rate and phase prediction (PI tracking loop)
            speed = speed + 0.02 * error
            estimate = estimate + speed + 0.3 * error
    
        # 3. Separating the bits into frames and validating them
        """
            One frame = 250 bits = 1 second:
              bits    0..19   20 equal bits
              bits   20..49   30 zero bits (if they read as ones, the whole frame is inverted)
              bits  50..249  200 bits = 25 bytes
                             bytes 0..22 = data
                             bytes 23..24 = CRC of the data
            We do not know where frames start, so we try every position.
        """
        # C2 does not say which station it measured but the C3 of the same receive channel does
        # We keep both in the order they were received and match them after the loop.
        c2_list = []    # (position, channel, unix_time, TIC)
        c3_list = []    # (position, channel, target_code, state)

        k = 0
        while k + 250 <= len(bits):
            frame = bits[k:k + 250]
            run_ok = len(set(frame[0:20])) == 1
            zeros_ok = len(set(frame[20:50])) == 1
            if run_ok and zeros_ok:
                inverted = frame[20] # 1 means the bits came out inverted
                payload = [b ^ inverted for b in frame[50:250]]          # undo inversion
                plain = [b ^ w for b, w in zip(payload, whitening)]      # undo whitening
                data = bits_to_bytes(plain)
                crc_received = data[23] * 256 + data[24]
                if crc16(data[0:23]) == crc_received:
                    # 4. Printing the content
                    if full:
                        print('%-6s %s' % (name, parse(data[0:23])))
                    else:
                        channel = data[2] >> 4
                        if data[0] == 0xC3:
                            c3_list.append((k, channel, data[11] & 0x1F, data[7]))
                        elif data[0] == 0xC2 and unsigned(data[7:12]) != 0:
                            c2_list.append((k, channel, unsigned(data[3:7]), unsigned(data[7:12]) * 5e-12))
                    k += 250 # next frame starts 250 bits later
                    continue
            k += 1 # no frame found: try one bit later

        # Target of each C2 = the last C3 of the same channel before it.
        # If the file starts before any C3, we take the first C3 after it, but only if that C3 is
        # in state 0x24 (measuring) as at the end of a session the next C3 already names the new
        # target (state 0x00) while the last C2s still carry the old measurement.
        for position, channel, unix_time, tic in c2_list:
            before = [code for pos, ch, code, state in c3_list if ch == channel and pos < position]
            after = [code for pos, ch, code, state in c3_list if ch == channel and pos > position and state == 0x24]
            if before:
                target = STATION_NAMES.get(before[-1], 'code%d' % before[-1])
            elif after:
                target = STATION_NAMES.get(after[0], 'code%d' % after[0])
            else:
                target = '?' # no usable C3 for this channel in the file
            measurements.append((unix_time, name, target, tic))

"""
    Short output (default). All the stations are sorted by time with a header line for every new day
    station  target  HHMMSS  TIC (s)
"""
if not full:
    current_date = None
    for unix_time, station, target, tic in sorted(measurements):
        moment = datetime.datetime.fromtimestamp(unix_time, datetime.timezone.utc)
        date = moment.strftime('%d-%m-%Y')
        if date != current_date:
            print('## Date ' + date)
            current_date = date
        print('%s %s %s %.12f' % (station, target, moment.strftime('%H%M%S'), tic))
