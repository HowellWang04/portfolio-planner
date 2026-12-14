# Which bird was that?

## Setup

I recorded short clips on one microphone near the lake and labeled 640 of them by hand.

## Classifier

A random forest from scikit-learn picks one of 9 species. I kept 20% of the clips aside and
never trained on them. On those clips the accuracy was 0.78. Clips with wind were
the hardest.

## Talking about it

I showed the confusion matrix to the campus birding club, where nobody programs, and
rewrote the captions after their questions.
