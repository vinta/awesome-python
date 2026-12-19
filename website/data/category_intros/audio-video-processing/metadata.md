Use Mutagen to edit MP3 metadata in Python, or tinytag if you just want to read it. Use beets to match a whole album to a MusicBrainz release.

How to choose:

- Fix a typo in a track title: Mutagen
- List the songs in a folder of MP3s: tinytag
- Look up the tags for a whole album: beets

### Mutagen

If you know the right title, use Mutagen to fix the ID3 tag. With [`audio = EasyID3("01.mp3")`](https://mutagen.readthedocs.io/en/latest/user/id3.html#easy-id3), set `audio["title"] = "Intro"` and call `audio.save()`.

### tinytag

If the filenames are just track numbers, use tinytag to list the songs. [`TinyTag.get("01.mp3").title`](https://github.com/tinytag/tinytag#usage) returns the title from the tag or `None` if it's missing.

### beets

Use beets with the [MusicBrainz plugin](https://docs.beets.io/en/latest/plugins/musicbrainz.html) to look up a whole album. Keep one album per folder and run [`beet import album/`](https://docs.beets.io/en/latest/guides/tagger.html#overview). If the prompt doesn't list your album, choose [Enter search](https://docs.beets.io/en/latest/guides/tagger.html#choices) and type in the artist and album name.
