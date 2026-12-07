# Astral Age — Pilot: One Minute of Star Magic

[![Astral Age Sprint](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c.svg)](https://make.fun/c/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)
[![Rank](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/veneraxyz/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c-entry-v1/rank.svg)](https://make.fun/c/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)
[![Reward](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/veneraxyz/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c-entry-v1/reward.svg)](https://make.fun/c/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)

A 60-second vertical pilot for an 80s New Age space magic fantasy series.
A hooded traveller meets a waking star-gate, crosses a bridge of light,
and stands under a dawn of new stars.

Everything is original and procedural: `make_video.py` rasterizes every
visual with PIL (fixed seeds) and renders the video and synthesized score
with ffmpeg — no borrowed footage, art, music, or characters.

- `video.mp4` — 1080x1920, H.264 + AAC, 60 s
- `keyframes.jpg` — 8 stills at equal spacing, 4x2 sheet (what the judge sees)
- `make_video.py` — the generator that made the video
- `main.py` — copies `keyframes.jpg` to `/output/entry.png`
