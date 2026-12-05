# Year 9 Revision Studio

A responsive, static Computer Science revision resource for the Year 9 midyear assessment.

Open `revision.html`. No build step or server account is required. Python runs locally in a Web Worker using pinned Pyodide 0.27.7, loaded only when the learner runs code.

## Learning resources

- 13 topic guides across Python, devices, sensors, logic and number conversion.
- 28 distinct coding exercises with progressive hints, worked explanations and 70 example test cases.
- 36 instant-feedback questions, six trace activities and six code-arrangement puzzles.
- Interactive eight-bit converter, truth-table practice and scenario questions.
- 13 original portrait micro-lessons: 40 seconds each, silent on-screen teaching, VTT captions and transcripts.
- Links to the fresh 80-mark practice paper and worked guide in Google Docs (school account required).

## Privacy and access

Practice code and progress are stored only in the browser. No student data is sent to a teacher or analytics service. Python's runtime is downloaded from jsDelivr; video assets are served from this repository. Google Docs retain their school access controls.

The actual examination, source images and private coverage audit are not included. All learning questions and videos use new examples.

## Runtime limits

The teaching runner supports core Python instructions used by these lessons. Imports are disabled. Long-running loops, excessive output and overly large ranges are stopped with learning feedback. The main page also provides a Stop button and a worker timeout. Checking uses fresh namespaces, multiple inputs where appropriate, exact expected output and required syntax features; it is formative practice, not secure assessment grading.

## Devices

The layout adapts to modern phone, tablet and Chromebook browser widths. All practice controls are keyboard accessible. Videos are user-initiated and pause when scrolled away. First-time Python and video loading require internet access. Browser storage does not sync between devices.
