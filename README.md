# Ragu2

Randomization statistics for ERP / EEG map series with a graphical user interface.
Ragu2 is a Python re-implementation and extension of the Matlab program
[Ragu](https://www.thomaskoenig.ch/index.php/software/ragu) (Koenig et al., 2011).

## Installation

Python 3.10 or newer is required.

```bash
cd Ragu2-python
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e .                   # or: pip install -r requirements.txt
```

## Starting the program

```bash
ragu2                     # after pip install -e .
python -m ragu2           # alternatively, from the Ragu2-python folder
python -m ragu2 project.mat   # open a saved project
```

## Features

| Menu | Content |
|---|---|
| File | Save, Save as..., Load, Exit (asks before discarding unsaved changes). Projects are Matlab `.mat` files. |
| Data → Import | Import data (file mask + condition tags as `SlurpData.m`, or a file-name table as `SlurpDataFromExcel.m`), Data properties (sampling interval, latency of the first frame), Montage (`.xyz/.sxyz` with axis orientation, Ragu `.mat` `Channel`, or 10-5 labels). Every import creates a top-level node. |
| Data → Process | Filter (Butterworth, zero phase, notch), Baseline correction, Info. Each step creates a child node; data cannot be filtered twice; nodes with analysis subnodes cannot be processed. |
| Data → Add Design | Within and between subject factors in one dialog (two tabs): any number of categorical or continuous (rank / interval) factors, correlation matrix between factors, 10000 stored permutations per factor; between-subject values from text files or Excel/CSV tables (as in Ragu). Creates a design node below the selected data node, before or after filtering / baseline correction; analyses are only possible on design nodes and the nodes below them. Each branch of the tree has exactly one design (several designs on the same data form separate branches); right-click → Show design... shows the design of any node (read only). |
| Analyze | Topographic Consistency (TCT, on data or on the residual of a topographic test node) · TANOVA (topographic tests), Contrasts (t-maps and a simple TANOVA, as Ragu's t-mapper) · GFP Tests · Identify Microstate Maps (identify maps with optional cross-validation and label smoothing, or load maps from labelled CSV text; maps are saved from their display), Microstate Statistics (randomization statistics of microstate features, incl. the leave-one-out approach for continuous between factors) · Options (randomization runs, p threshold, fixed or random seed). The analysis window, averaging and normalization are set in the dialog of each analysis. Every analysis creates an information node with editable notes. Overall statistics (global effect, global count, AUC, duration threshold) are in the context menu of TANOVA / GFP nodes. |
| View | Arrange all (all displays as separate, individually closable windows in the results panel), Show as tabs, Close all. |
| Help | Help system (F1) covering all functions and the statistics. |

Topographic tests, GFP tests and microstate statistics share one dialog: tick any number of
effects (main effects and interactions of any within and between factors); each creates its
own node, below an information node (*TANOVA*, *GFP* or *Microstate statistics*) that records the
effects, the filter and all parameters of the call. Topographic and GFP tests run as a *sequence* (each on the residual of the previous
one) or as separate sibling nodes. Every categorical factor can be used as a *filter*
that restricts the analysis to some of its levels (e.g. only Day 1 of a Day x Condition design;
factors of a tested effect keep at least two levels). Results open in tabs: effect size and
p over time, maps of the effect cells at the selected latency, and an MDS of the effect maps.
Right-click a node to view its data (or residual), the accumulated Type II / III explained
variance, to rename it, delete it or show all information about it.

The *Python calls* window below the tree logs every step as a call of `ragu2.Project`;
*Save script...* writes a script that reproduces the analysis.

## Citing

When a new version is started for the first time, Ragu2 asks you to acknowledge that you will cite the relevant papers:

- Ragu in general and the TANOVA: Habermann M, Weusmann D, Stein M, Koenig T (2018). A student's guide to randomization statistics for multichannel event-related potentials using Ragu. *Frontiers in Neuroscience*, 12, 355. https://doi.org/10.3389/fnins.2018.00355
- Microstate statistics: Koenig T, Stein M, Grieder M, Kottlow M (2014). A tutorial on data-driven methods for statistically assessing ERP topographies. *Brain Topography*, 27(1), 72-83. https://doi.org/10.1007/s10548-013-0310-1
- Topographic consistency test: Koenig T, Melie-García L (2010). A method to determine the presence of averaged event-related fields using randomization tests. *Brain Topography*, 23(3), 233-242. https://doi.org/10.1007/s10548-010-0142-1
- TANCOVA: Koenig T, Melie-García L, Stein M, Strik W, Lehmann C (2008). Establishing correlations of scalp field maps with other experimental variables using covariance analysis and resampling methods. *Clinical Neurophysiology*, 119(6), 1262-1270. https://doi.org/10.1016/j.clinph.2007.12.023

## Scripting

```python
from math import nan
from ragu2 import Project

prj = Project()
prj.import_data(directory='/data/oddball', mask='*_std.txt', conditions=['std', 'dev'])
prj.set_data_properties('N1', sampling_interval=2.0, onset=-100.0, unit='ms')
d = prj.add_design('N1', within=[{'name': 'Stim', 'type': 'categorical', 'values': [1.0, 2.0]}], seed=1)
prj.set_options(n_runs=5000, seed=None)
ids = prj.run_tests(d, [['Stim']], domain='topographic', normalize=True)
print(prj.node(ids[0]).results['p'])
# restricted to some levels of an unmodelled factor:
# prj.run_tests(d, [['Cond']], filters={'Day': [1.0]})
prj.save('results.mat')
```

## Data layout and file format

Data are held as `subjects x conditions x time frames x channels`. In Matlab:

```matlab
s = load('results.mat'); r = s.ragu2;
r.nodes{1}.data                              % S x C x T x E
r.nodes{1}.dataset.within{1}.permutations    % 10000 x S x C, 1-based
r.nodes{2}.results.p                         % p over time of a test node
```

## Tests

```bash
pip install pytest
python -m pytest tests
```

## License

GNU Affero General Public License v3 (see `LICENSE`), as the original Ragu.
