# Family Quiz Show

A voice quiz host for family video calls. It asks questions about your photos and speaks to each person in their language.

Built for the Sarvam Year-End Hackathon 2026.

**Status:** playable with two players, in Hindi and English. Questions come from an Immich library or four demo photos.

## Run it

You need Python 3.10 or newer with `requests`, and Google Chrome on a computer.

```sh
echo 'SARVAM_API_KEY=your-key' > .env
python3 server.py
```

Open http://localhost:8000, connect your mic and ask a question. Without a key you can still play by typing answers.

### Use your Immich photos

Add these to `.env`. The key needs the `asset.read` and `asset.view` permissions, plus `person.read` for names.

```
IMMICH_URL=http://your-immich:2283
IMMICH_API_KEY=your-immich-key
```

If the key should stay in a script of its own, set `IMMICH_HELPER=/path/to/script` instead. It is run as `script METHOD /path [json]` and prints the response.

No Immich? Try its public demo library with `python3 server.py --immich-demo`.

The quiz asks where a photo was taken, which year, or who is in it. It skips dates on photos with no camera details, such as WhatsApp forwards, because they are often wrong. It also never asks about the place most of your photos come from, and naming only the right state scores half.

### Play over Google Meet

To play over Google Meet, present the quiz tab with "Also share tab audio" on, then click **Connect Meet call** and pick the Meet tab. Check the sound first with the audio test page.

Run the tests with `python3 -m unittest`.

## What each Sarvam product does

| Product | Job |
|---|---|
| Bulbul v4 Flash | The host's voice |
| Saaras v4 | Turns spoken answers into text |
| Sarvam 105B Conversations | Works out the final answer from "2016... no, 2018" and writes the host's reply |
| Sarvam Prism | Decides whether "Banaras" counts as "Varanasi" |

Ordinary code compares years and keeps score. A right answer is worth 10 points, one year off is worth 5, and a steal is worth half.

Sent to Sarvam: spoken answers, player names, and the correct answer to each question, which can include the name of a person in your library. Photos are not sent.

## Demo photos

From Wikimedia Commons: [Varanasi](https://commons.wikimedia.org/wiki/File:Boats_on_the_Ganges_river_at_Munshi_Ghat,_Varanasi,_India_-_October_2014.jpg) by Rickard Törnblad (CC BY-SA 4.0), [Mysore](https://commons.wikimedia.org/wiki/File:Mysore_palace_at_night_01.jpg) by Pinakpani (CC BY-SA 4.0), [Hampi](https://commons.wikimedia.org/wiki/File:Stone_Chariot,_Hampi_2.jpg) by Ajayreddykalavalli (CC BY-SA 4.0) and [Marina Beach](https://commons.wikimedia.org/wiki/File:Marina_Beach,_Chennai_(evening).jpg) by B Balaji (CC BY-SA 2.0). Resized.
