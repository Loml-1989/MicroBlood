# The MicroBlood trailer, in Blood

`film/world.blood` draws the 3D scenes, `film/ink.blood` the dots and type, `film/editor.blood` the editor, `film/main.blood` holds the cut, and `film/sound.blood` makes the music. `font/` is Blood's own font package.

```sh
cd film
blood build --release -o ../filmbin
../filmbin sound ../sound.wav
../filmbin video 0 1080 | ffmpeg -f rawvideo -pix_fmt rgb24 -s 1920x1080 -r 30 -i - -i ../sound.wav \
  -c:v libx264 -crf 18 -pix_fmt yuv420p -c:a aac -b:a 256k ../trailer.mp4
```

Needs Blood 0.0.25 or newer, and ffmpeg. The first build downloads Blood's `audio` package.
