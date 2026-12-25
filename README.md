# Family Quiz Show

A voice quiz host for family video calls. It asks questions about your own photos and speaks to each person in their language.

Built for the Sarvam Year-End Hackathon 2026.

**Status:** testing whether a web page can speak into a Google Meet call and hear the answers. No quiz yet.

## Run the audio test

You need Google Chrome on a computer.

```sh
python3 -m http.server 8000 --bind 127.0.0.1
```

1. Join a Meet call with at least one other person.
2. Open http://localhost:8000 in another tab of the same Chrome window.
3. Follow the steps on the page.

Nothing is uploaded. Recordings stay in the page until you close it.
