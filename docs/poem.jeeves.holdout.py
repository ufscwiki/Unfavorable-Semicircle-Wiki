"""Reads the text spelled by the noise in HOLDOUT, or in RESET STRANGE YD.

    python3 read_holdout.py                          downloads HOLDOUT (62 MB) and reads it
    python3 read_holdout.py HOLDOUT.webm             the same, with a file you already have
    python3 read_holdout.py HOLDOUT.webm text.txt    also saves the bare text in text.txt
    python3 read_holdout.py -h                       shows this help

It needs Python 3, numpy (pip install numpy) and ffmpeg (ffmpeg.org), and takes about a minute.

What the program is GIVEN:
  - the length of a piece of noise, 1.000139 seconds (measured by analysis/holdout-file/edges.py);
  - the first 100 characters of the poem as read from FEND, FOND and MAX TEND, without line ends;
  - ten further words or phrases of that poem, used only in step 4.
Everything else it prints comes from the sound."""
import hashlib, os, re, shutil, subprocess, sys, urllib.request

if "-h" in sys.argv[1:] or "--help" in sys.argv[1:]: sys.exit(print(__doc__))
try: import numpy as np
except ImportError: sys.exit("This program needs numpy. Install it with: python3 -m pip install numpy")
if not shutil.which("ffmpeg"): sys.exit("This program needs ffmpeg, which decodes the sound. It is at https://ffmpeg.org")

# The video as YouTube served it, saved at the Internet Archive, with the SHA-1 it lists.
ARCHIVE = "https://archive.org/download/unfavorablesemicircle_201912/youtube2/"
NAME, SHA1 = "HOLDOUT.webm", "1042d866120bdc72ca72c98c40ce6a7b75210ee7"

def download():
    if not os.path.exists(NAME):
        print("downloading", NAME, "(62 MB)", flush=True)
        try: urllib.request.urlretrieve(ARCHIVE + NAME, NAME + ".part")
        except OSError as error: sys.exit(f"The download failed: {error}\nThe file is at {ARCHIVE + NAME}\nOnce you have it, run: python3 read_holdout.py HOLDOUT.webm")
        os.rename(NAME + ".part", NAME)
    with open(NAME, "rb") as file:
        if hashlib.sha1(file.read()).hexdigest() != SHA1: sys.exit(f"{NAME} is not the file this program was written for. Delete it and try again, or name your file after the command.")
    return NAME

video = sys.argv[1] if len(sys.argv) > 1 else download()
if not os.path.isfile(video): sys.exit(f"There is no file {video!r}. Run the program without a file name to download HOLDOUT, or with -h for help.")
print("reading", os.path.basename(video), flush=True)

RATE = 11025                 # samples a second. A quarter of HOLDOUT's own rate is enough to tell the noises apart
PIECE = 1.000139 * RATE      # samples in one piece of noise
OPENING = ("By the swing of the square man" "the tide of the seawater" "seeps beneath the hidden rock" "In the murkiness ")
WORDS = ["will soon", "arrive", "Violet", "A day in", "To generate", "synchronized", "While truth", "Such is", "Hidden best", "For the lost"]
assert len(OPENING) == 100

# STEP 1. Decode the sound: one number for each sample. Find where it begins and where it ends.
decoded = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", video, "-map", "0:a:0", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"], stdout=subprocess.PIPE)
if decoded.returncode: sys.exit(f"ffmpeg could not read the sound of {video!r}. Its own message is above.")
sound = np.frombuffer(decoded.stdout, "<f4")
loud = np.flatnonzero(np.abs(sound) > 0.2)
if len(loud) < 100 * PIECE / 10: sys.exit("This sound is too short or too quiet to be HOLDOUT or RESET STRANGE YD.")
start, end = loud[0], loud[-1]
pieces = round((end - start) / PIECE)
print(f"The sound runs from {start / RATE:.3f} to {end / RATE:.3f} seconds: {pieces} pieces of {PIECE / RATE:.6f} seconds.")

# STEP 2. Group the pieces. The middle 0.9 seconds of each is compared with one example of every kind met so far,
# moved by up to 20 samples either way. "Likeness" is the correlation: 1 is identical, 0 is unrelated.
# Under 0.8 with every example, the piece is a new kind. No text is used here.
SIZE, MIDDLE = 16384, int(0.9 * RATE)
examples, kinds, first, own, other = [], [], [], [], []
for k in range(pieces):
    a = start + round(k * PIECE + 0.05 * RATE)
    p = sound[a:a + MIDDLE].astype(float)
    p = p - p.mean()
    p = p / max(np.sqrt((p ** 2).sum()), 1e-9)
    spectrum = np.fft.rfft(p, SIZE)
    likeness = np.array([])
    if examples:
        c = np.fft.irfft(np.conj(examples) * spectrum, SIZE)
        likeness = np.maximum(c[:, :21].max(1), c[:, -20:].max(1))
    if likeness.size and likeness.max() >= 0.8:
        kinds.append(int(likeness.argmax()))
        s = np.sort(likeness)
        own.append(s[-1])
        other.append(s[-2] if len(s) > 1 else 0)
    else:
        examples.append(spectrum); first.append(k); kinds.append(len(examples) - 1)
print(f"They are copies of {len(examples)} different noises. Likeness to the own kind: {min(own):.3f} or more. To the next kind: {max(other):.3f} or less.")

# STEP 3. The key. Piece 1 is the first character of the opening, piece 2 the second, up to piece 100.
key, clashes = {}, 0
for kind, letter in zip(kinds, OPENING):
    if key.setdefault(kind, letter) != letter: clashes += 1
twice = len(key) - len(set(key.values()))
print(f"Key from pieces 1 to 100: {len(key)} noises for {len(set(key.values()))} characters. Noises that would need two characters: {clashes}. Characters that would need two noises: {twice}.")

if clashes: sys.exit("The noises do not fit the opening of the poem. This program reads only HOLDOUT and RESET STRANGE YD.")

def as_text(): return "".join(key.get(k, "?") for k in kinds)
def show(t):
    for i in range(0, len(t), 100): print(f"{i + 1:5d}  {t[i:i + 100]}")
before = as_text()
print(f"\nTHE TEXT WITH THAT KEY ALONE. ? is one of the {len(examples) - len(key)} noises that do not occur in the first 100 pieces ({before.count('?')} pieces).")
show(before)

# STEP 4. The other noises. Each phrase is looked up in the text above, where ? fits any letter that has no noise yet.
print("\nThe other noises:")
for phrase in WORDS:
    t = as_text()
    places = [i for i in range(len(t) - len(phrase)) if all(c == w or (c == "?" and w not in key.values()) for c, w in zip(t[i:i + len(phrase)], phrase))]
    readings = {tuple((kinds[i + j], w) for j, w in enumerate(phrase) if kinds[i + j] not in key) for i in places}
    assert len(readings) == 1, (phrase, readings)
    for kind, letter in sorted(set(readings.pop())):
        key[kind] = letter
        print(f"   {letter}  first in piece {first[kind] + 1:3d}, from {t[places[0]:places[0] + len(phrase)]!r} = {phrase!r}, found {len(places)} times; the noise occurs {kinds.count(kind)} times")
assert len(key) == len(examples) == len(set(key.values()))

text = as_text()
print(f"\nTHE WHOLE TEXT, uncorrected, {len(text)} characters:")
show(text)

print("\nHow often each noise occurs:")
for c in sorted(set(text), key=lambda c: (-text.count(c), c)): print(f"   {c if c != ' ' else 'space'} {text.count(c)}")
if len(sys.argv) > 2: open(sys.argv[2], "w").write(text)      # the bare text, for comparing two files
