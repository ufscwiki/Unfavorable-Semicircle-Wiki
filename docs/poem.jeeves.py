"""
Reads the hidden poem out of the sound of three YouTube videos. Written to be read, and for anyone to check.

    python3 read_poem.py                                downloads the videos (53 MB) and reads the poem
    python3 read_poem.py FEND.webm FOND.webm MAX.webm   the same, with files you already have

It needs Python 3, numpy (pip install numpy) and ffmpeg (ffmpeg.org), and takes a few minutes.

It is not given any word of the poem. What it is given: the page is 236 characters wide, and the 25 marks at
the start of FOND are the letters b to z. It prints two checks of that, on a blank and on the ten digits.
The steps have the same numbers here and in the guide on the wiki's page about the poem.

The idea: somebody opened a text file as if it were a sound recording. In a text file every character is a
number (a space is 32, "a" is 97, "b" is 98). In a sound recording every number is the height of the wave at
one moment. So the text became a wave, and the height of the wave gives the text back.
"""
import hashlib
import os
import subprocess
import sys
import urllib.parse
import urllib.request

import numpy as np

CHARACTERS_PER_SECOND = 100
SAMPLES_PER_CHARACTER = 441            # so 44,100 samples a second, as in the video
SAMPLES_PER_SECOND = CHARACTERS_PER_SECOND * SAMPLES_PER_CHARACTER
PAGE_WIDTH = 236                       # characters in a row; the alphabet in FEND 2 shows this
SPACE = 32
SILENCE = 128                          # in an 8-bit recording, silence is the number 128

# The videos as YouTube served them, saved at the Internet Archive in 2019, with the SHA-1 it lists for each.
ARCHIVE = "https://archive.org/download/unfavorablesemicircle_201912/youtube2/"
VIDEOS = [
    ("FEND 12-aHdHjDQxbOo.webm", "53526b8dd111ceb090ee627404616ba20dc6709e"),      # the poem starts at once
    ("FOND 0-3a9LSIXuKNc.webm", "f3cf31b8bf843435ff62a45771badf29763f161c"),       # the alphabet, then the poem
    ("\u2650MAX_TEND MALFORM-rc__oa08k4Q.webm", "c0fee7bd34e75b1e0319d2320128eb2ffe8077d7"),   # the same, very quiet
]


# ---------------------------------------------------------------- Steps 1 and 2. Get the wave out of the video

def download(name, sha1):
    if not os.path.exists(name):
        print("downloading", name)
        urllib.request.urlretrieve(ARCHIVE + urllib.parse.quote(name), name + ".part")
        os.rename(name + ".part", name)
    with open(name, "rb") as file:
        if hashlib.sha1(file.read()).hexdigest() != sha1:
            sys.exit(f"{name} is not the file this program was written for. Delete it and try again.")
    return name


def load_wave(video):
    """The sound as a list of heights, on the scale of an 8-bit recording: 0 to 255, with silence at 128."""
    command = ["ffmpeg", "-v", "error", "-i", video, "-map", "0:a:0", "-af", "aformat=channel_layouts=stereo,pan=mono|c0=c1", "-ar", str(SAMPLES_PER_SECOND), "-f", "f32le", "-"]
    # "pan" keeps the right channel only. FOND's poem is on the right. FEND and MAX TEND are the same on both sides
    right_channel = np.frombuffer(subprocess.run(command, stdout=subprocess.PIPE, check=True).stdout, dtype="<f4")
    return right_channel * np.float32(128) + np.float32(128)


def remove_high_pitches(wave):
    """100 characters a second cannot make any pitch above 50 Hz. What lies above is noise from the compression."""
    # Ten minutes at a time, to save memory. Each part is taken with a minute more on both sides, which is cut off again.
    result = np.empty(len(wave), dtype=np.float32)
    part, margin = 600 * SAMPLES_PER_SECOND, 60 * SAMPLES_PER_SECOND
    for start in range(0, len(wave), part):
        first = max(0, start - margin)
        piece = wave[first:start + part + margin]
        pitches = np.fft.rfft(piece)
        pitches[np.fft.rfftfreq(len(piece), 1 / SAMPLES_PER_SECOND) > CHARACTERS_PER_SECOND / 2] = 0
        result[start:start + part] = np.fft.irfft(pitches, len(piece))[start - first:start - first + part]
    return result


def cut_at_silence(wave):
    """The page ends where the sound first falls silent for a whole second. Keep only what comes before."""
    whole = len(wave) // SAMPLES_PER_SECOND * SAMPLES_PER_SECOND
    seconds = wave[:whole].reshape(-1, SAMPLES_PER_SECOND)
    is_silent = np.abs(seconds - SILENCE).max(axis=1) < 8
    if is_silent.any():
        wave = wave[:np.argmax(is_silent) * SAMPLES_PER_SECOND]
        last_sound = np.flatnonzero(np.abs(wave - SILENCE) >= 8)[-1]
        wave = wave[:last_sound - 2 * SAMPLES_PER_CHARACTER]
    return wave


# ---------------------------------------------------------------- Step 3. Read one height for each character

def read_heights(wave, delay):
    """
    The height of the wave once per character. `delay` says how far into each character to look.
    The copies differ in volume, so each is put on one scale here: a blank becomes 0, and silence becomes 96.
    """
    heights = wave[delay::SAMPLES_PER_CHARACTER]
    blank_height = np.median(heights)                 # most of the page is blank
    return (heights - blank_height) * (SILENCE - SPACE) / (SILENCE - blank_height)


def line_up(heights, first_heights):
    """
    Cut out the part of a copy that holds the poem, by sliding the first copy along it.
    Where the two are at the same character, high meets high, and the sum of their products is largest.
    """
    size = 2 ** int(np.ceil(np.log2(len(heights) + len(first_heights))))
    match = np.fft.irfft(np.fft.rfft(heights, size) * np.conj(np.fft.rfft(first_heights, size)), size)
    start = int(np.argmax(match[:len(heights)]))      # the products for every slide at once, by Fourier transform
    part = heights[start:start + len(first_heights)]
    return np.pad(part, (0, len(first_heights) - len(part))), start


# ---------------------------------------------------------------- Step 4. Undo the smear

# Slowing the text down turned each character from a single value into a peak with ripples on both sides.
# The ripples reach the neighbouring characters and change their heights. REACH is how many neighbours count.
# This is the shape that theory gives for one character. learn_smear() improves it later.
REACH = 100
distance = np.arange(-REACH, REACH + 1)
SWEEPS = 40
IDEAL_SMEAR = 0.944 * np.sinc(0.944 * distance) * np.kaiser(2 * REACH + 1, 4)


def remove_smear(heights, smear=IDEAL_SMEAR):
    """
    Most of the page is blank, so the few marks on it can be found one by one:
    take the tallest peak, write it down, subtract its ripples from the page, and look for the next tallest.
    Returns the size of every mark (0 where the page is blank) and what was left over at the end.
    """
    remaining = np.pad(heights, REACH)
    marks = np.zeros(len(remaining))

    def add_to_mark(place, amount):
        marks[place] += amount
        remaining[place - REACH:place + REACH + 1] -= amount * smear

    # First find the marks. Tall ones go first, since their ripples hide the small ones.
    for smallest in (60, 40, 25, 15, 8, 6):
        for _ in range(60):
            size = np.abs(remaining)
            size[:REACH] = size[-REACH:] = 0
            is_peak = (size >= smallest) & (size >= np.roll(size, 1)) & (size >= np.roll(size, -1))
            if not is_peak.any():
                break
            for place in np.flatnonzero(is_peak):
                add_to_mark(place, remaining[place] / smear[REACH])

    # Then go over them again and again, and correct each one by whatever its ripples still leave unexplained.
    for _ in range(SWEEPS):
        for place in np.flatnonzero(marks):
            around = remaining[place - REACH:place + REACH + 1]
            add_to_mark(place, around @ smear / (smear @ smear))

    return marks[REACH:-REACH], np.std(remaining)


def learn_smear(heights, marks):
    """
    The real ripples differ a little from the ideal ones. Every height near a mark is a sum of ripples:
        height = mark here x smear[0] + mark one place away x smear[1] + ...
    That gives thousands of equations with 201 unknowns, so the smear can be solved for (least squares).
    """
    neighbours = np.lib.stride_tricks.sliding_window_view(np.pad(marks, REACH), 2 * REACH + 1)[:, ::-1]
    near_a_mark = np.convolve(marks != 0, np.ones(5), "same") > 0
    return np.linalg.lstsq(neighbours[near_a_mark], heights[near_a_mark], rcond=None)[0]


def find_best_delay(wave):
    """Try places inside a character, and keep the one that explains the wave best: first roughly, then closely."""
    end = len(wave) // SAMPLES_PER_CHARACTER * SAMPLES_PER_CHARACTER
    sample = wave[end - 5000 * SAMPLES_PER_CHARACTER:end]     # the end, because MAX TEND has a voice at the start

    def left_over(delay):
        return remove_smear(read_heights(sample, delay))[1]

    rough = min(range(0, SAMPLES_PER_CHARACTER, 10), key=left_over)
    return min(range(max(0, rough - 9), rough + 10), key=left_over)


# ---------------------------------------------------------------- Steps 5 and 6. Lay the characters out as a page, and follow the poem

def lay_out(marks):
    """
    Give every mark its place on the page: 0, 1, 2 ... reading along the rows.
    Ordinary characters take one number. Special symbols take two or three (this is UTF-8), but one place.
    Returns {place on the page: position in the list of marks}.
    """
    page = {}
    place = i = 0
    while i < len(marks):
        if marks[i] != 0:
            page[place] = i
        numbers_used = 1 if marks[i] < 118 else 2 if marks[i] < 180 else 3
        i += numbers_used
        place += 1
    return page


def follow_the_poem(page):
    """
    The poem runs down the page. Each letter is one place below the letter before it, or one place to its right.
    An empty place on the way is a space. The other marks on the page are random.

    So the poem is the longest chain of marks that can be walked in this way. For each mark, in order, this
    finds the best chain that ends there, by adding it to the best chain that ends at a mark just before it.
    """
    score, previous, steps_taken = {}, {}, {}
    for here in sorted(page):
        score[here], previous[here], steps_taken[here] = 1.0, None, 1
        for steps, move, penalty in MOVES:
            before = here - move
            if before in score and score[before] + 1 - penalty > score[here]:
                score[here], previous[here], steps_taken[here] = score[before] + 1 - penalty, before, steps
    path = []
    here = max(score, key=score.get)
    while here is not None:
        path.append((here, steps_taken[here]))
        here = previous[here]
    return path[::-1]


def allowed_moves():
    """Every way to get from one letter to the next: (steps, how far along the text that is, penalty)."""
    moves = []
    for steps in range(1, 11):
        for down in range(steps + 1):
            across = steps - down
            penalty = 0.45 * (steps - 1)              # skipping places costs a little
            if down == 0:
                penalty += 0.02                       # when both are possible, prefer down
            moves.append((steps, down * PAGE_WIDTH + across, penalty))
            if 0 < across < down:                     # in six places, after a gap, the column slips to the left
                moves.append((steps, down * PAGE_WIDTH - across, penalty + 0.25))
    return moves


MOVES = allowed_moves()


# ---------------------------------------------------------------- Steps 7 and 8. Turn sizes into letters

def to_character(number):
    number = round(float(number))
    if 32 < number < 127:
        return chr(number)
    return "\n" if 8 < number < 16 else "\ufffd"      # 13 and 10 end a line; \ufffd is a symbol we can't identify


def scale_from_alphabet(heights, smear):
    """
    A first scale: how big a mark is for each character. FOND has an alphabet page before the poem: 35 marks, one below the
    other. The first 25 are b to z (the a is cut off), so their numbers are known: 98 to 122. The marks rise
    evenly, and a straight line through them gives the scale.
    """
    # This page rests a little lower than the poem's page, so sizes are measured from its own blank height.
    # The volume is the same, because both pages are in one recording.
    marks, _ = remove_smear(heights - np.median(heights), smear)
    alphabet = marks[marks > 10][:35]
    slope, offset = np.polyfit(alphabet[:25], [ord(letter) for letter in "bcdefghijklmnopqrstuvwxyz"], 1)

    # Two checks. A blank was not used for the line, but should come out as 32. Nor were the digits.
    print(f"   scale from the letters b to z: a blank comes out as {offset:.1f}, and should be {SPACE}")
    print("   the digits come out as", *np.round(slope * alphabet[25:] + offset, 1))
    print("            and should be", *[ord(digit) for digit in "1234567890"])
    return slope, offset


def refine_scale(copies, numbers):
    """
    Characters are whole numbers, so on the right scale the marks lie close to whole numbers. The first scale is
    good enough to round most of them correctly. So: average the copies, round, fit each copy to the rounded
    numbers with a straight line, and repeat until the rounded numbers stay the same. No word is needed for this.
    `copies` holds the sizes of the marks on the poem's path in each copy, `numbers` the same on the first scale.
    Returns a straight line (slope, offset) and a weight for each copy. A copy with smaller errors counts for more.
    """
    average = np.mean(numbers, axis=0)
    ordinary = (average > 32.5) & (average < 126.5)   # leave out the symbols and the line ends
    weights = np.ones(len(copies))
    rounded = None
    for _ in range(50):
        average = np.average(numbers, axis=0, weights=weights)[ordinary]
        if rounded is not None and np.array_equal(np.round(average), rounded):
            break
        rounded = np.round(average)
        lines = [np.polyfit(marks[ordinary], rounded, 1) for marks in copies]
        numbers = [np.polyval(line, marks) for line, marks in zip(lines, copies)]
        weights = [1 / np.std(number[ordinary] - rounded) ** 2 for number in numbers]

    # Two checks. A blank was not used for the lines, but should come out as 32.
    print("\nscale refined on the reading itself")
    print("   a blank comes out as", *[f"{offset:.1f}" for _, offset in lines], f"in the three copies, and should be {SPACE}")
    print(f"   typical distance from a whole number: {np.std(average - rounded):.3f} (numbers without meaning would give 0.289)")
    return lines, weights


def write_out(numbers, page, path):
    text = "".join(" " * (steps - 1) + to_character(numbers[page[place]]) for place, steps in path)
    return "\n".join(line.strip() for line in text.split("\n") if line.strip())


# ---------------------------------------------------------------- All together

def main(videos):
    copies = []
    for video in videos:
        print("reading", os.path.basename(video))
        wave = cut_at_silence(remove_high_pitches(load_wave(video)))
        heights = whole = read_heights(wave, find_best_delay(wave))
        if copies:
            heights, start = line_up(whole, copies[0][0])
            print(f"   the poem starts {start / CHARACTERS_PER_SECOND:.2f} seconds in")
        first_try, _ = remove_smear(heights)
        smear = learn_smear(heights, first_try)
        marks, _ = remove_smear(heights, smear)
        copies.append((heights, marks))
        if len(copies) == 2:                          # this is FOND
            slope, offset = scale_from_alphabet(whole[:start - 100], smear)

    # FEND 12 decides which places on the page are marked. Its path through the page is used for all the copies.
    page = lay_out(copies[0][1])
    path = follow_the_poem(page)
    on_path = [page[place] for place, _ in path]

    # The first scale is FOND's, from the alphabet. The other copies differ in volume, so each is fitted to FOND.
    marks_on_path = [marks[on_path] for _, marks in copies]
    fond = slope * marks_on_path[1] + offset
    first_numbers = [np.polyval(np.polyfit(marks, fond, 1), marks) for marks in marks_on_path]
    lines, weights = refine_scale(marks_on_path, first_numbers)

    numbers = [np.polyval(line, marks) for line, (_, marks) in zip(lines, copies)]
    print("\n" + write_out(np.average(numbers, axis=0, weights=weights), page, path))


if __name__ == "__main__":
    main(sys.argv[1:] or [download(name, sha1) for name, sha1 in VIDEOS])
