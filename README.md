# Family Quiz Show

A voice quiz host for family video calls. It asks questions about your photos and speaks to each person in their language.

Built for the Sarvam Year-End Hackathon 2026.

**Status:** a playable first round with four demo photos, two players, Hindi and English. Coming next: your own photos from Immich.

## Run it

You need Python 3 with `requests`, and Google Chrome on a computer.

```sh
echo 'SARVAM_API_KEY=your-key' > .env
python3 server.py
```

Open http://localhost:8000, connect your mic and ask a question. Without a key you can still play by typing answers.

To play over Google Meet, present the quiz tab with "Also share tab audio" on, then click **Connect Meet call** and pick the Meet tab. Check the sound first with the audio test page.

Run the tests with `python3 -m unittest`.

## What each Sarvam product does

| Product | Job |
|---|---|
| Bulbul v4 Flash | The host's voice |
| Saaras v4 | Turns spoken answers into text |
| Sarvam 105B Conversations | Works out the final answer from "2016... no, 2018" and writes the host's reply |
| Sarvam Prism | Decides whether "Banaras" counts as "Varanasi" |

Ordinary code compares years and keeps score.

Spoken answers and player names are sent to Sarvam. Photos are not.

## Demo photos

From Wikimedia Commons: [Varanasi](https://commons.wikimedia.org/wiki/File:Boats_on_the_Ganges_river_at_Munshi_Ghat,_Varanasi,_India_-_October_2014.jpg) by Rickard Törnblad (CC BY-SA 4.0), [Mysore](https://commons.wikimedia.org/wiki/File:Mysore_palace_at_night_01.jpg) by Pinakpani (CC BY-SA 4.0), [Hampi](https://commons.wikimedia.org/wiki/File:Stone_Chariot,_Hampi_2.jpg) by Ajayreddykalavalli (CC BY-SA 4.0) and [Marina Beach](https://commons.wikimedia.org/wiki/File:Marina_Beach,_Chennai_(evening).jpg) by B Balaji (CC BY-SA 2.0). Resized.
