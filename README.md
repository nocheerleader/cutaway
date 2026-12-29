# Cutaway

Cutaway turns one captioned video into a reading page. The transcript follows the selected caption track. You can change the pictures without changing the words.

## Using Cutaway

For a new copy, follow the [Windows setup](#windows-setup) first.

1. Double-click [Start Cutaway.cmd](Start%20Cutaway.cmd). Keep the window open while using [the local app](http://127.0.0.1:8765/). If the app is running, the launcher reopens it.
2. Paste a public YouTube link and click **Make page**. Alternatively, choose **Use local files** and pair a video with its UTF-8 SRT or WebVTT captions. The [import code](app.py) does not change the original files.
3. Start with **Balanced**. Try **Fewer**, **More** or **None**. Hover over a picture and click the × to hide it. **Restore hidden** brings the pictures back. For YouTube pages, click a picture or timestamp to watch from that second.
4. **Save HTML** saves a self-contained copy with the current pictures. You can read it offline. The YouTube links still need the internet.
5. To remove a page, click the bin beside it in **Library**. Check the title and choose **Delete**. This permanently removes the saved transcript and stills. Original videos and exported HTML files stay intact.

Cutaway creates a local folder called `library/` for captions, metadata and JPEGs. [Git ignores](.gitignore) that folder. [The server](app.py) listens on this computer only and removes its temporary video copy after conversion. The [reader](web/app.js) remembers picture choices in this browser. Stop a copy you launched with Ctrl+C in its window.

## How the pictures work

[The frame picker](frames.py) checks three small samples per second for colour changes, detail and motion. It favours clear views after cuts and gives extra weight to moments without captions. It compares candidates with both neighbouring pictures and skips near-duplicates. More adds pictures to Balanced, which includes all the pictures in Fewer. A static shot may look the same in all three modes.

It can miss a quick expression or a subtle movement. It cannot tell which moment is the punchline. The [YouTube importer](youtube.py) favours English captions and can use automatic captions. It doesn't sign in, bypass access restrictions or transcribe audio. The [caption parser](captions.py) keeps the track's wording, including mistakes. A video without usable captions needs a separate subtitle file.

## Windows setup

Use Python 3.12 and Node 24 on PATH. From the project directory in PowerShell, run the following commands.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest -v test_cutaway
& '.\Start Cutaway.cmd'
```

The [dependencies](requirements.txt) include the FFmpeg binary. [Tests](test_cutaway.py) generate a short silent clip locally and check frame choices, subtitle formats, link handling and library deletion.

Inspired by [obra/Youtube2Webpage](https://github.com/obra/Youtube2Webpage). Try the same [19-second example video](https://www.youtube.com/watch?v=jNQXAC9IVRw) to see the different picture settings.
