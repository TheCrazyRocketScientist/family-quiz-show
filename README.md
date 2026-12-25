# Family Quiz Show

A quiz show about your own family's photos, for calls with people you don't see enough. One person tells the stories behind a few photos. An AI host then runs the whole show out loud: questions with four answers, a money ladder, lifelines and "Shall I lock it?", speaking to each player in Hindi or English.

The host remembers. Tell it once that Asha fell off a scooter in Goa, and it may bring that up three games later.

Built for the Sarvam Year-End Hackathon, "Call Family More" track.

## Run it

You need Python 3.10 or newer with `requests`, and Google Chrome on a computer.

```sh
echo 'SARVAM_API_KEY=your-key' > .env
python3 server.py
```

1. Open the **game master's page**, http://localhost:8000/studio.html. Add photos and tell the story behind each one, by voice or typing. Tap a person or thing to spotlight it. Drag across a giveaway, such as a signboard, to cover it until the answer.
2. Check the questions. The green answer is the right one.
3. Open **the stage**, http://localhost:8000, connect your mic and start. The host does the rest. From your own page you can accept an answer, skip, pause, or tell the host what to say.

There are two ways to play. In the **hot seat**, players take turns, with lifelines and a money ladder. In **Fastest voice**, everyone answers at once by saying their name and then the answer, and the first right one wins.

With no photos added, the stage plays four demo questions.

### Play over Google Meet

On the stage, click **Connect Meet call** and pick the Meet tab with its audio. Then present the stage tab in Meet with "Also share tab audio" on. Never present the game master's page: it has the answers. Check the sound first with the audio test page.

### Pick photos from Immich

Add `IMMICH_URL` and `IMMICH_API_KEY` to `.env`. The key needs `asset.read` and `asset.view`. If the key should stay in a script of its own, set `IMMICH_HELPER=/path/to/script` instead; it is run as `script METHOD /path [json]`. To try it without a library, run `python3 server.py --immich-demo`.

Run the tests with `python3 -m unittest`.

## What each Sarvam product does

| Product | Job |
|---|---|
| Saaras v4 | Hears the game master's stories and the players' answers |
| Sarvam 105B Conversations | Turns a story into facts and a question in two languages; writes the host's remarks |
| Sarvam Prism | Works out what a player meant ("the second one", "पचास पचास लगा दो", "no wait"); rejects questions the story doesn't support; stops the host making up family stories |
| Bulbul v4 Flash | The host's voice |

## Privacy

- **Photos stay on the computer running the quiz,** unless you share the stage in a call. They are saved in `family/`, which git ignores, without their location or camera details.
- **Spotlights are made in the browser** by a small model included in this repo (MediaPipe Magic Touch), not by a cloud service.
- **The pages can't send anything elsewhere.** A content security policy makes the browser block every other site.
- **Sarvam gets speech and text:** recorded stories and answers, the facts and questions made from them, and players' names. Sarvam's [privacy policy](https://www.sarvam.ai/privacy-policy) says it may train on your content unless you opt out in your account settings, so opt out before using real family stories.
- **The host only records after asking a question,** and the screen says so. It does not listen during "Ask the family". While it is listening on a Meet call, it hears everyone on the call.

## Credits

- Demo photos from Wikimedia Commons: [Varanasi](https://commons.wikimedia.org/wiki/File:Boats_on_the_Ganges_river_at_Munshi_Ghat,_Varanasi,_India_-_October_2014.jpg) by Rickard Törnblad (CC BY-SA 4.0), [Mysore](https://commons.wikimedia.org/wiki/File:Mysore_palace_at_night_01.jpg) by Pinakpani (CC BY-SA 4.0), [Hampi](https://commons.wikimedia.org/wiki/File:Stone_Chariot,_Hampi_2.jpg) by Ajayreddykalavalli (CC BY-SA 4.0) and [Marina Beach](https://commons.wikimedia.org/wiki/File:Marina_Beach,_Chennai_(evening).jpg) by B Balaji (CC BY-SA 2.0). Resized.
- Font: Baloo 2, SIL Open Font License (`static/fonts/OFL.txt`).
- Spotlight: MediaPipe Tasks Vision and Magic Touch by Google, Apache License 2.0 (`static/vendor/LICENSE`).
