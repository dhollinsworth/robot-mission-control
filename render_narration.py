import json, subprocess as sp, tempfile
from pathlib import Path
import numpy as np
import soundfile as sf
from kokoro_onnx import Kokoro

scripts = {
  "basics": [
    "Imagine you're tracking a journey. Here, distance stores the number fourteen.",
    "What happens if you type fourteen yourself? Python reads your answer as text.",
    "To calculate with that answer, convert it to a whole number first.",
    "Now add fourteen and eight. Divide the total by two, and you get eleven.",
    "Before you run the last example, predict the answer. Did you get twenty-one?"
  ],
  "for-loops": [
    "When you know how many turns you need, try a for loop.",
    "Start at two and stop before six. Which numbers will we visit?",
    "Follow the lap number as it changes. Two, three, four, then five.",
    "Look at the indentation. Move repeats inside the loop. Done appears once, afterwards.",
    "What if the range just says six? Start at zero and finish at five."
  ],
  "while-loops": [
    "Imagine a fuel counter starting at six. We'll keep going while there's enough fuel.",
    "Six is at least two, so print six and take away two.",
    "Now we've got four. The next turns print four, then two.",
    "At zero, the condition becomes false. Python moves past the loop.",
    "What if we forgot to subtract the fuel? We'd keep printing six."
  ],
  "selection": [
    "Suppose forty is your target. Start by reading the score as a whole number.",
    "Is forty above the target? No, so Python skips this branch.",
    "Is it exactly on target? Two equals signs let us test that.",
    "The matching branch prints the message. Python skips the other choices.",
    "Try thirty-nine, forty, and forty-one. Can you predict each message?"
  ],
  "data-types": [
    "Counting people? Use an integer. Measuring someone's height? A float can hold the decimal part.",
    "A name is text. A yes-or-no answer can be stored as a Boolean.",
    "Watch the quotes. As text, nine followed by two becomes ninety-two.",
    "For addition, convert the text first. Nine plus two now gives eleven.",
    "Think about a price, a name, and a count. Which type suits each one?"
  ],
  "operators": [
    "Read each comparison as a question. Its answer will be true or false.",
    "At least includes the boundary. Forty is at least forty, even though it isn't greater.",
    "One equals sign stores a value. Two equals signs ask whether values match.",
    "Put the actual numbers into the comparison. Is the statement still true?",
    "Try saying this condition aloud. If the values differ, print the message."
  ],
  "logic-gates": [
    "Each input is either zero or one. The gate decides which output you get.",
    "An AND gate needs both inputs to be one. One zero switches the output off.",
    "An OR gate needs just one input switched on. Both can be on, too.",
    "A NOT gate flips its single input. Zero becomes one, and one becomes zero.",
    "Work down the truth table one row at a time. Apply the same rule each time."
  ],
  "binary-denary": [
    "Start on the right at one. Moving left, double the value of each column.",
    "A one means count this column. A zero means leave it out.",
    "Here the ones line up with sixteen, four, and one.",
    "Add those three values together. Sixteen plus four plus one makes twenty-one.",
    "The zeros at the front add nothing. The answer is still twenty-one."
  ],
  "denary-binary": [
    "Let's write one hundred and fifty in binary. Set out eight place values first.",
    "One hundred and twenty-eight fits. Mark that column with a one. Twenty-two remains.",
    "Skip sixty-four and thirty-two. Sixteen fits, so now you've got six left.",
    "Choose four, then two. You've reached zero, so leave the ones column off.",
    "Add your chosen columns back together. Do they make one hundred and fifty?"
  ],
  "binary-hex": [
    "Split the eight bits in half. Each group of four becomes one hexadecimal digit.",
    "In the first group, only two and one are switched on. That gives three.",
    "In the next group, eight and four are switched on. Together, they make twelve.",
    "After nine, hexadecimal uses letters. Ten is A, eleven is B, and twelve is C.",
    "Keep the groups in order. Three followed by C gives the answer, three C."
  ],
  "debugging": [
    "Start where Python reports the error. Sometimes the missing symbol is on the line above.",
    "Look at the end of the condition. Can you spot the missing colon?",
    "Are we asking whether two values match? Then we need two equals signs.",
    "Follow the indentation. Which message should appear only when the condition is true?",
    "Running without an error is a start. Test a value whose answer you already know."
  ],
  "devices": [
    "Follow the information. Does it travel into the computer, or out to the user?",
    "Think of typing a letter or speaking into a microphone. Both send information in.",
    "Now picture a monitor or a speaker. Both send information out.",
    "At a library desk, a barcode scanner reads the code on the book.",
    "A touchscreen works both ways. It displays a picture and detects your touch."
  ],
  "sensors": [
    "Think of a sensor as a measuring device. Its reading goes into the computer.",
    "Inside a fridge, a temperature sensor measures how warm the air is.",
    "In a greenhouse, a humidity sensor measures water vapour in the air.",
    "A passive infrared sensor detects changes as a warm person moves past.",
    "When explaining a sensor, say what it measures and how the system uses that reading."
  ]
}
voice = Kokoro('/tmp/kokoro-v1.0.onnx','/tmp/voices-v1.0.bin')
with tempfile.TemporaryDirectory() as tmp:
    for topic, cues in scripts.items():
        parts = []
        target = Path('media',topic+'.mp4')
        prior = np.frombuffer(sp.check_output(['ffmpeg','-v','error','-i',str(target),'-map','0:a','-ar','24000','-ac','1','-f','f32le','-']),dtype='<f4')
        for index, cue in enumerate(cues):
            samples, rate = voice.create(cue, voice='bm_george', speed=1.0, lang='en-gb')
            assert np.isfinite(samples).all() and np.max(np.abs(samples)) > .01
            old = prior[index*192000:(index+1)*192000]
            active = np.flatnonzero(np.abs(old) > .012)
            assert len(active) and rate == 24000
            ending = min(7.72,max(1.,active[-1]/24000+.12))
            factor = np.clip(len(samples)/(rate*ending),.88,1.16)
            if abs(factor-1)>.025:
                samples, rate = voice.create(cue, voice='bm_george', speed=float(factor), lang='en-gb')
            if len(samples) > rate * 7.8:
                samples, rate = voice.create(cue, voice='bm_george', speed=len(samples)/(rate*7.65), lang='en-gb')
            if len(samples)>rate*7.95:
                sf.write(tmp+'/long.wav',samples,rate)
                sp.run(['ffmpeg','-v','error','-y','-i',tmp+'/long.wav','-af',f'atempo={len(samples)/(rate*7.8)}',tmp+'/short.wav'],check=True)
                samples,rate=sf.read(tmp+'/short.wav')
            assert len(samples) <= rate * 8
            parts.append(np.pad(samples,(0,rate*8-len(samples))))
        sf.write(tmp+'/voice.wav',np.concatenate(parts),rate)
        target = Path('media',topic+'.mp4')
        sp.run(['ffmpeg','-loglevel','error','-y','-i',str(target),'-i',tmp+'/voice.wav','-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-b:a','96k','-movflags','+faststart',tmp+'/output.mp4'], check=True)
        target.write_bytes(Path(tmp+'/output.mp4').read_bytes())
