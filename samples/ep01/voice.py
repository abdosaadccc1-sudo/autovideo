import re, pathlib, asyncio, edge_tts
from build import scenes
async def main():
    pathlib.Path('audio').mkdir(exist_ok=True)
    for s, lines in enumerate(scenes(), 1):
        for l, line in enumerate(lines, 1):
            await edge_tts.Communicate(re.sub('[«»]', '', line), 'ar-EG-ShakirNeural', rate='-8%').save(f'audio/{s:02}_{l:02}.mp3')
        print('scene', s)
if __name__ == '__main__': asyncio.run(main())
