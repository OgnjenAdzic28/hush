# Curved motion and typing

Use timeline events for an app that needs a continuous stroke or spaced
key events. Points are relative to the target window. The middle point
pulls the curve toward it. Use a glide to move without drawing.

    0 glide 300 20,80 60,10 120,80
    340 stroke 450 120,80 160,150 220,80

For a focused text field, this sequence types Hi with 85 ms between key
presses. Key names use the same layout as tap. Prefer set for exact text.

    0 keys 85 shift+h i

Each stroke presses and releases once. Keep pointer gestures separate
from other presses and drags. A target may ignore background moves.
Read back the result before treating an action as complete.
