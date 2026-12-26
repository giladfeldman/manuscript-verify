# Figures: check them, and redraw them when that is part of the job

## Contents
- When this applies
- Checking the figures the paper has
- Redrawing: the steps
- Choosing a figure
- Checking what is DRAWN
- Putting new pictures into the Word file
- Notes, captions and the last look

## When this applies

Every run opens every figure (`mv-item-list.md`). Redrawing is part of `prepare`, and only when the user wants it or when a figure is wrong. The
default is to keep the authors' figures. Any plotting package will do (ggplot2, ggstatsplot and others). If a figure is redrawn, the old
code and the old pictures stay: put the new ones next to them.

## Checking the figures the paper has

- Compare every drawn value that can be read with the table and the output row: means, bars, intervals, printed tests.
- Which intervals are drawn? A picture cannot show whether bars are standard errors or 95% intervals; the plotting code can (FIG-CAPTION-01).
- Is the text readable, is anything cut off, is the legend complete, does the order of the groups match the text?

## Redrawing: the steps

1. **List** every figure of the main text and the supplementary: number, caption, what it shows, which analysis it belongs to, and the picture
   file under `word/media/` in the .docx.
2. **Choose** the figure for each analysis (next section) and write the choice and its reason in the run folder. Show the user one example before you redraw
   the whole set.
3. **Separate the plotting from the analysis.** The analysis script writes the plotted data, without identifiers, and the results to files; the
   figure script reads only those. Do not change the R version or the packages of the analysis for the sake of the figures. Run the
   analysis again and confirm that its earlier output is unchanged.
4. **Check what is drawn** (below), and only then write the picture files, at 300 dpi for Word and as vector PDF.
5. **Open every picture**, at the size at which it will be printed.
6. **Ask a second model** that can look at images: `assets/figure-consult-brief.md` is a template.
7. **Swap the pictures** as tracked changes (below).

## Choosing a figure

| Data | A good default |
|---|---|
| yes/no outcome by condition | percentage with a Wilson 95% interval, as points with bars; no pie charts |
| bounded or heaped scores, 2 to 4 groups (amounts of money, ratings from 1 to 10) | raw points spread in width only, with a violin, mean and 95% interval; whole-number axis for whole-number scales |
| continuous scores, 2 to 4 groups | raincloud: points, distribution, mean with interval |
| two or three factors | means with 95% intervals over faint raw points; tests named with the words on the axes |
| correlation | scatter plot with r and its interval; one panel per level when there are people and items |
| mediation, moderation | a diagram or plot with intervals and the indirect effect, or one table of coefficients |

- **No test on a handful of averages.** A scatter plot of 5 to 9 condition means gets no p value, no fitted line and no band.
- **Combine**: one figure with several panels per study or question is easier to read than many single ones. Descriptive tables can move to the
  supplementary with a pointer. In a Registered Report, do not touch tables and figures of the accepted part, and give a map from the
  old numbers to the new ones. Say whose numbering each column uses.
- An analysis for which your package has no fitting plot gets the nearest honest one, and the note says what it shows. Never draw a test that the design does not support.

## Checking what is DRAWN

A check that computes everything again proves the analysis, not the picture. Read the plot object itself (`ggplot_build()` for
ggplot2; `extract_stats()` for ggstatsplot) and compare it with the analysis:

- **Tests printed in the figure**: statistic, df, p, effect size, interval and n, at the printed precision, each term exactly once.
- **Means and intervals, by place**: the value drawn at THIS condition and colour, not "somewhere among the bars". A check of membership passes
  two conditions drawn in each other's place. Exactly one interval per cell, at its own mean.
- **Every panel**, not only the first.
- **Reference lines and curves** against a formula written separately in the check.
- **An independent source**: do not check points against the table they were drawn from. Compute them again from the raw values.
- **Text inside the canvas**: nothing cut off, no overlapping labels; summary points not moved sideways by the random spread.
- **Seed** every random spread of points.
- **Never pass on nothing**: a check whose list of values is empty fails.
- **Fresh**: the pictures are newer than the script and its input.
- **Show that it can fail**: change one value per type of figure in a copy and see the check stop.

## Putting new pictures into the Word file

`redline.py` changes text only. Run `assets/swap_figures.py` after it (or `finish_copy.py --figures`): the old picture becomes a tracked deletion,
the new one a tracked insertion in the same place, with a comment.

```bash
python <skill>/assets/swap_figures.py REVIEW.docx figures.yaml --source-root <project>
python <skill>/assets/swap_figures.py --check BASE.docx REVIEW.docx figures.yaml --source-root <project>
```

- `action: swap | delete | insert`; the fields are described at the top of the program. `width_in` and `max_height_in` set the printed size: the picture must fit
  the page WITH its caption (about 7.7 inches of height for a caption of three double-spaced lines on US Letter, 8.2 for one line).
- `--check` proves that rejecting all changes gives back the old pictures and accepting all gives the new ones. It does not check which
  caption stands beside which picture; look at the pages for that.
- Merged figures: rewrite one caption per new figure, delete the captions and notes of the old ones as blocks, and number figures by their
  first mention in the text.
- A moved table is REBUILT from the output files and compared cell by cell with the old one. Any difference that you did not expect stops the build.
- A caption in Word is often "Figure 4", a line break, and the title. Write anchors with the break (`"Figure 4\nThe title"`), and change the number and
  the title in two edits.
- A correction that writes a number names where it comes from in `derivation` ("Figure 3 becomes 2 because Figure 2 was deleted"), or it is held back as a comment. Read the lines WITHHELD
  and NOT APPLIED of every run.
- `assets/finish/apa_bounded.py --check-text accepted.txt` finds leading zeros on statistics that cannot exceed 1, also negative ones and those in
  intervals.

## Notes, captions and the last look

- Each note says what is drawn: raw points, distributions, means and the kind of interval, reference lines, random spread, sample. Take what the
  figure prints from the output of the check, not from memory, and write the note after you have seen the picture.
- Removing a sentence can remove the only citation of a reference. Check the reference list afterwards.
- **Look at the pages as they will be read.** `python <skill>/assets/render_figure_pages.py REVIEW.docx <folder>` renders the pages with pictures
  (Windows with Word; it stops while Word is open) and reports a caption that was separated from its picture. Look at the whole page: headers,
  colours and spacing too. On other systems export a PDF and look at it, or report this check as NOT RUN.
