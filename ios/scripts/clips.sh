#!/bin/bash
# Speech for the tests, made by macOS: ios/build/clips/*.wav, 16 kHz, one channel.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build/clips
cp ../tests/sample_tts.wav build/clips/sample.wav
make() { say -o "build/clips/$1.wav" --file-format=WAVE --data-format=LEI16@16000 "$2"; }
make correction "Um, let's meet on Tuesday, no, wait, Wednesday at five thirty in the afternoon."
make shopping "I need to buy eggs, milk, bread, and a bag of apples."
make enter "Please send me the invoice for twelve hundred dollars. Press enter."
make short "Thank you."
make long "The weather was nice this morning, so I walked to the office instead of driving. On the way I met an old friend who told me \
about his new job. He works for a company that builds bridges, and he travels a lot. We talked for a while, and then I had to hurry because \
my first meeting started at nine. After the meeting I wrote two letters and called the bank. In the afternoon it began to rain, so I took \
the bus home and read a book until dinner."
ls -la build/clips
