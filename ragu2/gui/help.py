"""Help system of Ragu2."""
from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets

from .citation import references_html

CSS = """
<style>
body { font-family: sans-serif; font-size: 10.5pt; line-height: 135%; }
h1 { font-size: 16pt; } h2 { font-size: 13pt; margin-top: 14px; } h3 { font-size: 11pt; }
code, pre { font-family: monospace; background: #f2f2f2; }
td, th { padding: 3px 8px; border-bottom: 1px solid #ddd; vertical-align: top; }
.note { background: #fff6dd; padding: 6px; }
.what { background: #eef4fb; padding: 6px; }
</style>
"""

ICONS = """
<table cellspacing=3>
<tr><td><img src="icon:raw"></td><td>imported (raw) data</td>
<td><img src="icon:processed"></td><td>processed data (filter, baseline)</td></tr>
<tr><td><img src="icon:design"></td><td>design (within and between subject factors)</td>
<td></td><td></td></tr>
<tr><td><img src="icon:analysis_run"></td><td>information node of an analysis</td>
<td><img src="icon:tct"></td><td>topographic consistency test</td></tr>
<tr><td><img src="icon:topographic_test"></td><td>topographic test (TANOVA)</td>
<td><img src="icon:gfp_test"></td><td>GFP test</td></tr>
<tr><td><img src="icon:microstate_maps"></td><td>microstate maps</td>
<td><img src="icon:microstate_stats"></td><td>microstate statistics</td></tr>
</table>
"""

# (title, level, html): level 0 = section, level 1 = subsection
TOPICS = [
# ======================================================================= concept
("General concept", 0, """
<h1>Ragu2: the general concept</h1>
<p>Ragu2 computes randomization statistics on event-related potential (ERP) map series. It is a
re-implementation and extension of the Matlab program <i>Ragu</i> (Koenig et al., 2011). It tests
whether a condition elicits a <b>consistent</b> scalp field across subjects (TCT), whether experimental
factors affect the <b>topography</b> (TANOVA) or the <b>strength</b> (GFP) of the scalp field, compares
pairs of conditions or groups map by map (contrasts, t-maps), and describes the ERPs as sequences of
<b>microstates</b> whose features are tested in the same way.</p>
<p>Everything Ragu2 holds is organised as a <b>tree of nodes</b> (left of the main window). Four ideas
explain how the tree works; they are described on the following pages:</p>
<ol>
<li><b>Nodes inherit data</b> from their parent node, minus what a model of the parent accounts for.</li>
<li><b>Every node has a viewer</b> that shows its data or what its model accounts for.</li>
<li><b>Every analysis produces an information node</b>, with subnodes that hold the constituents of the
statistical model (one subnode per tested effect).</li>
<li>Everything done is <b>recorded as Python calls</b>, so an analysis can be repeated exactly.</li>
</ol>
<h2>The main window</h2>
<ul>
<li><b>Tree</b> (left): data and analyses. Double-click a node to open its viewer; right-click for more
(other views of its data, explained variance, rename, information, delete). The icons show the node type:
""" + ICONS + """
The icons are read from <code>ragu2/gui/icon_files</code> (one file per node type; a <code>.png</code> is
used before an <code>.svg</code>) and can be replaced; <code>python -m ragu2.gui.icons</code> recreates
missing files.</li>
<li><b>Python calls</b> (below the tree): the record of all steps (see <i>Files produced by Ragu2</i>).</li>
<li><b>Results panel</b> (right): the viewers, as tabs or as tiled windows (see <i>Views</i>).</li>
<li><b>Time fields</b> (windows, latencies, durations) in dialogs and viewers step by one sampling
interval of the data with the arrow buttons and keys; other values can be typed.</li>
<li>Every node and every saved file records the version of Ragu2 used (<i>Info...</i>).</li>
</ul>
<h2>Menus</h2>
<table>
<tr><td><b>File</b></td><td>Open, Open Recent | Close, Save, Save As | Exit.</td></tr>
<tr><td><b>Data</b></td><td>Import (Import Data, Data Properties, Montage), Process (Filter, Baseline
Correction, Info) and Add Design (within and between subject factors).</td></tr>
<tr><td><b>Analyze</b></td><td>Topographic Consistency | TANOVA, Contrasts (t-Maps) | GFP Tests |
Identify Microstate Maps (or load them from a file), Microstate Statistics | Options (randomization runs,
p threshold, random seed).</td></tr>
<tr><td><b>View</b></td><td>Arrange All, Show as Tabs | Close All.</td></tr>
<tr><td><b>Help</b></td><td>Help Contents, Check for Updates, About Ragu2.</td></tr>
</table>
<h2>A typical analysis</h2>
<ol>
<li><i>Data &rarr; Import</i>: read the ERP files, set the time axis and the montage.</li>
<li>Optionally <i>Data &rarr; Process</i>: filter and/or baseline-correct (creates child nodes).</li>
<li><i>Data &rarr; Add Design</i>: define the within and between subject factors (creates a design node;
analyses start from it or from nodes below it).</li>
<li><i>Analyze &rarr; Topographic Consistency</i>: check that the maps are consistent across subjects.</li>
<li><i>Analyze &rarr; TANOVA</i> / <i>GFP Tests</i>: choose the effects, the analysis window and, if
needed, a filter; then right-click a result &rarr; <i>Overall Statistics</i> for the correction across
time.</li>
<li>Optionally <i>Contrasts</i> for specific comparisons and the microstate analysis.</li>
<li><i>File &rarr; Save</i>: everything is stored in one Matlab-readable file.</li>
</ol>
"""),
("Nodes inherit data from their parents", 1, """
<h1>Nodes inherit data from their parents</h1>
<p>Every node of the tree has data: the data it received from its parent, possibly reduced by what a
statistical model of the parent accounts for.</p>
<ul>
<li><b>Imported data</b> form a top-level node. Every import creates a new one; several data sets can be
held at the same time.</li>
<li><b>Processed data</b> (filter, baseline correction) are child nodes that hold a transformed copy of
their parent's data. The parent is kept, so several versions (e.g. different filters) can coexist.</li>
<li><b>Design nodes</b> pass on the data of their parent unchanged and add the factors (within and between
subject design) to them. Every node below a design node uses its design; a branch has exactly one design.
Statistical analyses are only possible on design nodes and the nodes
below them.</li>
<li><b>Test nodes</b> (TANOVA, GFP tests) contain a model: the part of the data explained by the tested
effect. A test node passes on its <b>residual</b>, i.e. its input minus what its model accounts for. A
test placed below a test node therefore analyses what the previous effects left unexplained. This is how
a sequence of tests is built: W1 is tested on the data, W2 on the data without the W1 effect, and so on.
Test nodes do not store their residual; it is recomputed when needed.</li>
<li><b>TCT</b> and <b>contrasts</b> can be run on a data node or on a topographic test node; on a test
node they use its residual (e.g. is there a consistent topography left after an effect is removed?).</li>
<li><b>Microstate maps</b> are computed on the data of a data node; the microstate statistics below them use
the same data.</li>
<li><b>Information nodes</b> pass on the data of the node they were started on.</li>
</ul>
<p>Nodes below a node depend on it: deleting a node deletes everything below it, processing is disabled
for data nodes that have analysis nodes below them, and designs cannot be changed (add a new design node
instead). Right-click a node and choose <i>Info...</i> to see how its data came about (import
parameters, processing steps, design, analysis parameters).</p>
"""),
("Every node has a viewer", 1, """
<h1>Every node has a viewer</h1>
<p>Double-clicking a node opens its viewer in the results panel. The viewer shows what the node
contributes:</p>
<table>
<tr><td><b>Data node</b></td><td>The data viewer: ERPs of the selected subjects and conditions, with
maps.</td></tr>
<tr><td><b>Design node</b></td><td>The design dialog with its within and between subject factors, read
only.</td></tr>
<tr><td><b>Information node</b></td><td>The parameters of the analysis and editable notes.</td></tr>
<tr><td><b>Test node</b> (TANOVA, GFP)</td><td>What the model of the tested effect accounts for: its
effect size and p-value over time, the maps (or GFP values) of the cells of the effect, and an MDS of
the cell maps.</td></tr>
<tr><td><b>TCT node</b></td><td>p-values and GFP of the mean maps of every group and condition cell,
and the mean maps or t-maps of all cells at the selected time.</td></tr>
<tr><td><b>Microstate maps / statistics</b></td><td>The maps, their assignment to the ERPs of the cells,
and the p-values of the microstate features.</td></tr>
</table>
<p>Further views of a node are available by right-click: the data a test received or passes on (input,
residual, removed effect), the explained variance of a sequence of tests, and the overall statistics.
All viewers are linked: selecting a latency or an interval in one moves the selection in all others.
See <i>Views</i>.</p>
"""),
("Analyses produce information nodes", 1, """
<h1>Every analysis produces an information node</h1>
<p>Every call of the TCT, the topographic tests, the GFP tests or the microstate statistics creates an
<b>information node</b> named <i>TCT</i>, <i>TANOVA</i>, <i>GFP</i> or <i>Microstate statistics</i>
(followed by the filter, if one was used, e.g. <i>TANOVA [Day=1]</i>). Below it are the
<b>constituents of the selected statistical model</b>: one subnode per tested effect (e.g. <i>Cond</i>,
<i>Group</i>, <i>Cond &times; Group</i>), named by the effect only, or the TCT result named by its
stratification.</p>
<ul>
<li>For tests run as a <b>sequence</b>, the effect nodes form a chain: each is the child of the previous one
and tests the residual of it. For tests run <b>separately</b>, they are siblings below the information node.</li>
<li>Microstate statistics form a cascade in the order of the effects; all effects are tested on the same
data, the cascade records the order.</li>
</ul>
<p>The viewer of the information node lists what was analysed: the start node, the effects in their
order, the node structure, the filter with the conditions and subjects used, the levels of the modelled
factors, the analysis window, averaging and normalization, the randomization runs, threshold and seed, and
the minimal p of every result. It also has a <b>Notes</b> field for your own comments (purpose of the
analysis, interpretation); the notes are saved with the project and shown in <i>Info...</i>.</p>
<p>To continue a sequence, select its last test node and start new tests there. Selecting the information
node and starting an analysis starts it from the node the information node belongs to.</p>
"""),
# ======================================================================= preparing
("Preparing an analysis", 0, """
<h1>Preparing an analysis</h1>
<p>Before any statistics, Ragu2 needs the data, their time axis and electrode positions, and a design
that says which factors the subjects and conditions belong to. Optionally, the data are filtered and
baseline-corrected. These steps are described on the following pages:</p>
<ul>
<li><b>Data import</b>: ERP files, time axis, montage.</li>
<li><b>Defining the full design</b>: within and between subject factors, as a design node.</li>
<li><b>Filtering</b>: band-pass and notch filters.</li>
<li><b>Baseline correction</b>.</li>
</ul>
<p>Processing steps and designs create new child nodes and keep the original data, so different
preprocessing variants and designs can be compared. Designs can be added before or after filtering and
baseline correction, but not below statistical analyses. <i>Data &rarr; Process &rarr; Info</i> lists the import parameters and all
processing steps that lead to the selected node.</p>
"""),
("Data import", 1, """
<h1>Data import</h1>
<h2>Data &rarr; Import &rarr; Import Data...</h2>
<p>Ragu2 reads ASCII files that contain one ERP each (one subject, one condition). By default, every
row of a file is a time frame and every column a channel; check <i>transpose</i> if the files hold
channels in rows. Columns may be separated by blanks, tabs, commas or semicolons.</p>
<h3>Files identified by a mask and condition tags</h3>
<p>This is the method of Ragu's <code>SlurpData</code>. The <b>file mask</b> is a wildcard that selects
the files of <i>one</i> condition across all subjects, e.g. <code>*_Std.txt</code>. The <b>condition
tags</b> are substrings of the file names that differ between conditions, e.g. <code>Std</code> and
<code>Dev</code>. For every file found with the mask, the condition tag is replaced by each tag to find
the files of the other conditions. Example: with files <code>S01_Std.txt, S01_Dev.txt, S02_Std.txt, ...</code>,
use mask <code>*_Std.txt</code> and tags <code>Std</code>, <code>Dev</code>. Matching ignores case.</p>
<h3>Files listed in a table</h3>
<p>An Excel (.xlsx) or CSV file whose first row contains the condition names and every further row the
file names of one subject (Ragu's <code>SlurpDataFromExcel</code>). Empty cells are missing data.</p>
<h3>Options</h3>
<ul>
<li><b>Average reference</b>: the mean across channels is subtracted from every map (recommended; all
topographic analyses assume average-referenced data).</li>
<li><b>Missing files allowed</b>: missing ERPs are set to NaN. Subjects with missing data are left out of
tests that need the missing condition.</li>
</ul>
<p>The data are held as <i>subjects &times; conditions &times; time frames &times; channels</i>.
Importing creates a new top-level node.</p>
<h2>Data properties</h2>
<p><i>Data &rarr; Import &rarr; Data Properties...</i> defines the time axis: the <b>sampling interval</b>
(e.g. 2 ms for 500 Hz) and the <b>latency of the first time frame</b> (e.g. -100 ms). The unit is used for
labels; filtering needs ms or s.</p>
<h2>Montage</h2>
<p><i>Data &rarr; Import &rarr; Montage</i> defines the electrode positions, needed to display maps.</p>
<ul>
<li><b>.xyz / .sxyz</b> text files as used by Ragu: a header line with the number of channels, then one
line per channel with x, y, z and the label. The dialog lets you set which column holds which axis and
their directions; the top and side views show the result (nose up).</li>
<li><b>.mat</b> files with a Ragu / BrainVision Analyzer <code>Channel</code> structure (Name with Theta /
Phi / Radius or CoordsTheta / CoordsPhi / CoordsRadius), also as a field of another variable (e.g.
<code>rd.Channel</code> of a Ragu file); EEGLAB <code>chanlocs</code> (also inside an <code>EEG</code>
structure) and Matlab v7.3 files are read as well. Channels without coordinates are looked up in the 10-5
system by name; otherwise they are left out of the maps.</li>
<li><b>Labels</b>: standard 10-5 positions are looked up for labels such as Fp1, Cz, PO8 (typed in or
read from a text file).</li>
</ul>
<p>The montage must have as many channels as the data, in the same order.</p>
"""),
("Defining the full design", 1, """
<h1>Defining the full design</h1>
<p><i>Data &rarr; Add Design...</i> defines the factors of the data of the selected node (imported or
processed data without a design above it). The dialog has two tabs, <b>Within subject factors</b> (one value per
condition) and <b>Between subject factors</b> (one value per subject). When you click OK, the permutations of
all factors are generated and a new <b>design node</b> named after its factors, e.g. <i>Design (Day &times;
Condition &times; Group)</i>, is placed below the selected node.</p>
<ul>
<li>Statistical analyses (TCT, TANOVA, GFP tests, contrasts, microstates) are only possible on a design node
or on nodes below it; the Analyze menu is disabled elsewhere.</li>
<li>A design can be added before or after filtering and baseline correction: processing a design node creates
processed data below it that keep the design; a design added to processed data applies to them only.</li>
<li>Every branch of the tree has exactly one design: a design cannot be added below another design. Several
designs can be added to the same data as separate branches (sibling design nodes, e.g. to compare codings of
the conditions).</li>
<li>Designs are not edited after they are created, because analyses depend on them. Right-click any node
&rarr; <i>Show Design...</i> shows the design that applies to the node in the same dialog, read only.
Double-clicking a design node opens the <b>design viewer</b>: as the data viewer, but the table lists the
cells of the design (combinations of the levels of the categorical between factors in rows, of the within
factors in columns, with one header row per within factor and the number of subjects in each cell; a click
on a level in a header row selects all cells below it). Selecting cells shows the mean across the subjects of each
selected cell, averaged over the selected cells (butterfly plot, GFP and the map at the selected latency). To change a design, add a new one to the node above it and delete the old design
node if it is no longer needed.</li>
</ul>
<p>Define <b>all</b> factors of the study in one design. Each analysis later selects what it models: any
factor or combination of factors can be tested, and any categorical factor can be used as a filter that
restricts an analysis to some of its levels (e.g. only Day 1, or only conditions 1 and 3). There is
therefore no need for separate designs for sub-analyses.</p>
<h2>Within subject factors tab</h2>
<p>A table with one row per condition and one column per within subject factor; any number of factors
can be defined. Enter the level of every condition;
conditions with the same level are combined, empty cells exclude a condition from tests involving the
factor. <i>Fill factorial design</i> creates crossed factors from the condition order (e.g. 2 &times; 3).</p>
<h2>Between subject factors tab</h2>
<p>A table with one row per subject and one column per between subject factor; any number of factors
can be defined (e.g. Group, Sex and Age), categorical and continuous ones mixed. Unchecking
<i>Include</i> removes a subject from all analyses (e.g. outliers); an empty cell excludes the subject only
from tests of that factor. Values can be typed in (or assigned to selected cells with <i>Set selected
cells</i>), loaded from a text file with one value per subject (as in Ragu; one factor per file), or
imported from an Excel / CSV table: select the column with the subject codes and one or several columns
with the variables, each of which becomes a factor. The first <i>n</i> characters of the code are compared with the file name of the
subject's first condition (or the subject label). Text categories (e.g. "male", "female") are coded 1, 2,
... and keep their text as level labels.</p>
<h2>Factor types</h2>
<ul><li><b>Categorical</b>: values are level codes; level labels can be edited.</li>
<li><b>Continuous</b>: values are at least rank scaled (e.g. age, reaction time, symptom scores). The
effect is the covariance map of the data with the standardized predictor (TANCOVA).</li></ul>
<p>Both types can be combined in any interaction.</p>
<h2>Association between factors</h2>
<p>The dialogs show the first canonical correlation between every pair of factors (for two continuous
factors, the absolute Pearson correlation). 0 means orthogonal factors. Non-orthogonal factors share
variance, so the order of tests in a sequence matters.</p>
<h2>Permutations</h2>
<p>When a design is added, 10000 random permutations are generated and stored for every factor (with
the random seed of the Options). A permutation of a factor changes <b>only that factor</b>; every
observation keeps its values of all other factors:</p>
<ul>
<li><b>Within factors</b>: in each subject, the levels of the factor are randomly relabelled, consistently
across the cells of the other within factors (e.g. in a 2 &times; 2 design, a W1 permutation either leaves
a subject's data as they are or swaps W1 = 1 and W1 = 2 at both levels of W2).</li>
<li><b>Between factors</b>: subjects are shuffled only among subjects with the same levels of the other
categorical between factors.</li>
</ul>
<p>A test of an interaction combines the permutations of its factors, so every permutation is reachable
from permutations of the single factors (Ragu's option to prevent factor crossing). If a within factor is
not fully crossed with the others, its conditions are shuffled within the cells of the other factors, and
the program says so. When a test uses only part of the units (missing data, filters), the stored
permutations are restricted to these units by following their cycles, which keeps this structure. All
tests use the stored permutations, so results are reproducible.</p>
<p class="note">With few subjects, the number of distinct permutations can be small (e.g. 2<sup>n</sup>
for a two-level within factor and n subjects), which limits the smallest attainable p-value.</p>
"""),
("Filtering", 1, """
<h1>Filtering</h1>
<p><i>Data &rarr; Process &rarr; Filter</i> applies a Butterworth IIR filter, specified by the low cut
and/or high cut frequency (-3 dB, i.e. half power), the filter order, and an optional notch (e.g. 50 Hz).
As in Ragu, the filter is applied forward and backward (zero phase), so the effective attenuation at the
cut-off frequencies is -6 dB. A band-pass needs an even order. The dialog shows the power response.</p>
<p>The filtered data form a new child node; the unfiltered data are kept.</p>
<p class="note">Data cannot be filtered twice: filtering is disabled if the data have already been
filtered at any earlier step, and for nodes that have analysis nodes below them.</p>
<p>Filtering the <i>data</i> in time is different from the <i>filter</i> of an analysis, which restricts
the analysis to some levels of the factors (see <i>Analyzing the data</i>).</p>
"""),
("Baseline correction", 1, """
<h1>Baseline correction</h1>
<p><i>Data &rarr; Process &rarr; Baseline Correction...</i> subtracts the mean of the chosen latency window
from each channel of each ERP. The corrected data form a new child node. Baseline correction can follow
filtering (select the filtered node first).</p>
<p class="note">Processing is disabled for nodes that have analysis subnodes.</p>
<p><i>Data &rarr; Process &rarr; Info</i> lists the import parameters and all processing steps that lead to
the selected node.</p>
"""),
# ======================================================================= analyzing
("Analyzing the data", 0, """
<h1>Analyzing the data</h1>
<p>The <i>Analyze</i> menu contains the topographic consistency test (TCT), the topographic and GFP tests
(TANOVA), the overall statistics, the contrasts and the microstate analysis. Each is described on its own
page, first how to run it in Ragu2, then what it does, then the references.</p>
<h2>The effects dialog</h2>
<p>Topographic tests, GFP tests and microstate statistics use the same dialog:</p>
<ul>
<li><b>Effects</b>: all factors and their combinations (interactions), within and between factors alike.
Tick any number of them (<i>All</i> / <i>None</i>; double-click toggles). The ticked effects appear on the
right in the order of the new nodes, which <i>Up</i> / <i>Down</i> change. Every effect creates its own
node below a new information node.</li>
<li><b>Analysis window</b>: the latency range analysed (<i>Whole epoch</i> or from / to), whether the data are
<b>averaged across the window</b> (one test of the mean instead of one test per time frame), and, for the
TANOVA, whether all maps are <b>normalized to GFP = 1</b> (testing the topography independently of the
field strength). Tests started from a test node keep the normalization of its sequence. The values last
used are proposed the next time. (The microstate statistics have their own window settings.)</li>
<li><b>Node structure</b> (TANOVA, GFP): <i>Sequence</i> (each effect tested on the residual of the
previous one; the nodes form a chain) or <i>Separate</i> (every effect tested on the data of the selected
node; sibling nodes).</li>
<li><b>Filter</b>: untick levels of categorical factors to restrict the analysis to the remaining levels,
e.g. only Day 1 of a Day &times; Condition design. Factors of a ticked effect can be filtered too, as
long as two of their levels remain (with three conditions, unticking condition 2 tests conditions 1 vs 3).
Within factors remove conditions, between factors remove subjects. The permutations are restricted to the
kept data, so the result equals that of a data set that contains only these data. Tests started from a
filtered node keep its filter (it can be narrowed, not widened).</li>
<li><b>Display all results</b>: open a viewer for every new result node; otherwise the information node is
selected and results open on double-click. The setting is remembered.</li>
</ul>
<p>The dialog warns if an effect has already been tested further up the tree on the same data, or if, in
a sequence, a lower-order effect is tested after an interaction that contains it.</p>
<h2>Options</h2>
<p><i>Analyze &rarr; Options</i> (at the bottom of the menu) holds the settings shared by all analyses:</p>
<table>
<tr><td><b>Randomization runs</b></td><td>Number of runs including the observed data (default 5000,
maximum 10001 given 10000 stored permutations). The smallest possible p-value is 1 / runs.</td></tr>
<tr><td><b>p threshold</b></td><td>Used for significance displays, the TCT, hit counts and the duration
statistics.</td></tr>
<tr><td><b>Random seed</b></td><td>Either a new random seed for every analysis, or a <b>fixed seed</b>
used by all analyses that draw random numbers: the permutations created with a design, the TCT, the
contrasts and the identification of microstates (k-means starts, cross-validation splits). With a fixed
seed, repeating an analysis gives identical results. The seed used is stored with every result.</td></tr>
</table>
<p>The settings in effect are stored with every result.</p>
<p>A randomization p-value is never zero: its smallest possible value is 1 / number of runs. p-values
too small for the number of decimals shown are therefore displayed as <i>p &lt; 0.0001</i> (or
<i>p &lt; 0.001</i> where three decimals are shown).</p>
"""),
("The TCT", 1, """
<h1>Topographic consistency test (TCT)</h1>
<h2>In Ragu2</h2>
<p>Select a data node (or a topographic test node, to test its residual) and choose <i>Analyze &rarr;
Topographic Consistency</i>. The dialog offers every stratification the design permits:</p>
<ul>
<li><i>Groups</i>: any combination of the categorical between subject factors; the test is computed
separately for every combination of their levels (none selected: all included subjects form one group).</li>
<li><i>Conditions</i>: every condition separately; every combination of the levels of the selected within
factors (the conditions of a combination averaged in every subject); or all conditions averaged.</li>
<li><i>Analysis window</i> and averaging across it.</li>
</ul>
<p>The dialog shows the number of groups (with their sizes) and condition cells. The result is a <b>TCT
node</b> below a <b>TCT information node</b>. Its viewer has one row per condition cell and one column per
group: grey bars show p-values, the black line the GFP of the mean map, green periods consistent maps.
<i>Duration threshold</i> shows only consistent periods longer than the critical duration found in the
randomization runs. Next to the curves, the maps of all cells are shown in the same arrangement, at the
time selected by clicking in any cell (drag to average an interval; the selection is linked to the other
views), each with its p-value (green: below threshold). <i>Map</i> switches all maps
between the mean maps (common colour scale) and the t-maps (one-sample t of every channel across subjects, with a constant colour
scale shared with the contrasts).</p>
<h2 class="what">What it does</h2>
<p>The TCT tests, for every condition cell, group and time frame, whether the mean map across subjects is
stronger than expected if the subjects' maps were unrelated. The statistic is the GFP (standard deviation
across channels) of the mean map. Its null distribution is obtained by shuffling the channels of every
subject independently, which destroys any common topography while keeping each subject's map strength.
p is the proportion of runs with a GFP at least as large as the observed one. A consistent topography is
a prerequisite for interpreting TANOVA results: if the maps of a condition are not consistent, a
significant TANOVA may reflect differences in consistency rather than different sources. The hit count
p tests the number of significant time frames across the window against the randomization runs.</p>
<h2>References</h2>
<ul><li>Koenig T, Melie-Garc&iacute;a L (2010). A method to determine the presence of averaged
event-related fields using randomization tests. <i>Brain Topography</i>, 23, 233-242.</li></ul>
"""),
("The TANOVA", 1, """
<h1>Topographic analysis of variance (TANOVA) and GFP tests</h1>
<h2>In Ragu2</h2>
<p>Select a data node (or a test node, to continue a sequence) and choose <i>Analyze &rarr; TANOVA</i>
(or <i>GFP Tests</i>). In the effects dialog, tick the effects, set the analysis window,
normalization, node structure and filter (see <i>Analyzing the data</i>). Every effect creates a test
node below a <i>TANOVA</i> (or <i>GFP</i>) information node.</p>
<p>The viewer of a test node shows, left, the effect size over time (with the range of the randomization
runs) and the p-value (black line; green background: significant periods, red dashed line: threshold). Click to select a time point, drag to
select an interval, double-click to select the whole significant period. Right: the maps of every cell of
the effect at the selection (between subject factors across rows, within factors across columns;
<i>Swap rows / columns</i> transposes the grid), and a multidimensional scaling (MDS) of the cell maps with
the maps at the ends of the MDS axes. <i>MDS range</i> (or the mouse wheel over the MDS plot) zooms the
MDS out or in. <i>Enlarge MDS</i> (or a double-click on the MDS plot) opens the MDS in a view of its
own, with larger labels and axis maps, that can be resized freely (e.g. as a window with <i>View &rarr;
Arrange All</i>); it has its own range setting and follows the time selection of the linked views. In the
MDS, each factor of the cells is shown by its own feature of the points: the factor with the most levels by
the fill colour, the next by the symbol, then by the edge colour and by a coloured background (halo); a
legend per factor gives the coding. The points are labelled with their levels (e.g. <i>Group 1, correct,
Day 1</i>); with more than four factors, the labels alone identify the cells. <i>Show</i> selects</p>
<ul><li><b>Conditional mean maps</b>: the mean maps of the cells, computed on the data of the node the
sequence starts from (not normalized); for continuous predictors, the cell mean &plusmn; the regression
map for one standard deviation.</li>
<li><b>Effect maps</b>: the part of the test's input explained by the effect (the model removed by the
test). They sum to zero across cells and span at most as many independent maps as the effect has degrees
of freedom (shown in the selection line). An effect with one degree of freedom (a two-level factor, or an
interaction of two-level factors) has only one effect map: all cells show it with a positive or negative
sign.</li></ul>
<p>GFP tests show the GFP per cell as a grouped bar graph instead of maps.</p>
<p><b>Overall Statistics</b> (right-click a test node &rarr; <i>Overall Statistics</i>, or a <i>TANOVA</i> /
<i>GFP</i> information node for all its tests) correct for testing many time frames; they are computed the
first time and shown in a table with their randomization distributions:</p>
<table>
<tr><td><b>Global effect</b></td><td>Mean effect size across the window, compared to the same mean in every
randomization run.</td></tr>
<tr><td><b>Global count</b></td><td>Number of time frames with p below threshold, compared to the counts
obtained when every randomization run is treated as data.</td></tr>
<tr><td><b>AUC</b></td><td>&minus;2 &times; mean log p across the window, compared to its randomization
distribution.</td></tr>
<tr><td><b>Duration threshold</b></td><td>The durations of periods with p below threshold across all
randomization runs give the critical duration exceeded by chance in only threshold &times; 100% of the
periods; significant periods longer than this are listed.</td></tr>
</table>
<h2 class="what">What it does</h2>
<p>For a combination of factors, the data (subjects &times; conditions, every map) are projected onto the
space of the <i>pure</i> effect: the space of the cell means of the factors involved, orthogonal to the
grand mean and to all lower-order effects (e.g. the main effects contained in an interaction). For balanced
designs this is the usual ANOVA decomposition; for continuous factors it is the covariance map of the data
with the predictor (TANCOVA). The <b>effect size</b> is the root mean square of this effect model across
all observations and channels, i.e. the global field power of the effect; for a two-level categorical
factor it equals the effect size of Ragu's TANOVA. Because
the effect is measured on whole maps, no electrodes have to be chosen in advance. With maps normalized to
GFP = 1, only differences in topography, i.e. in the configuration of active sources, are tested.</p>
<p>The null distribution is obtained from the stored permutations of the factors involved (within
factors: conditions relabelled within each subject; between factors: subjects shuffled). p at each time
frame is the proportion of randomization runs with an effect size at least as large as the observed one.
In a sequence, each test removes its effect model from the data; the next test analyses the residual.
For non-orthogonal designs the order therefore matters; the explained-variance view compares the
sequential result with Type II and Type III estimates.</p>
<p><b>GFP tests</b> apply exactly the same logic to the global field power of every (non-normalized) map,
i.e. they test the strength of the field independently of its topography.</p>
<h2>References</h2>
<ul>
<li>Koenig T, Kottlow M, Stein M, Melie-Garc&iacute;a L (2011). Ragu: a free tool for the analysis of EEG and
MEG event-related scalp field data using global randomization statistics. <i>Computational Intelligence
and Neuroscience</i>, 938925.</li>
<li>Habermann M, Weusmann D, Stein M, Koenig T (2018). A student's guide to randomization statistics for
multichannel event-related potentials using Ragu. <i>Frontiers in Neuroscience</i>, 12, 355.</li>
<li>Koenig T, Melie-Garc&iacute;a L, Stein M, Strik W, Lehmann C (2008). Establishing correlations of scalp
field maps with other experimental variables using covariance analysis and resampling methods.
<i>Clinical Neurophysiology</i>, 119, 1262-1270. (TANCOVA)</li>
<li>Murray MM, Brunet D, Michel CM (2008). Topographic ERP analyses: a step-by-step tutorial review.
<i>Brain Topography</i>, 20, 249-264.</li>
</ul>
"""),
("Pairwise contrasts", 1, """
<h1>Pairwise contrasts (t-maps)</h1>
<h2>In Ragu2</h2>
<p><i>Analyze &rarr; Contrasts (t-Maps)</i> opens a viewer for user-defined contrasts, as the t-mapper of
Ragu. It works on the data of the selected node (for a topographic test node, on its residual).</p>
<ul>
<li><b>Groups defined by</b>: a categorical between factor whose levels can be chosen on each side, or all
subjects.</li>
<li><b>Positive / negative side</b>: the groups and the conditions averaged on each side; optionally,
baseline conditions are subtracted (e.g. (B &minus; A) of group 1 versus (B &minus; A) of group 2).</li>
<li><b>Window</b>: the data are averaged over this latency window. With <i>Follow the selection of linked
displays</i>, the window follows the selection in the other viewers and the contrast is recomputed.</li>
<li><b>Normalize</b>: maps are scaled to GFP = 1 before averaging.</li>
</ul>
<p>The viewer shows the mean maps of both sides and their difference, the t-maps of both sides against
zero and the t-map of the contrast (constant colour scale, <i>t-map colour scale</i>, shared by all t-maps;
contour lines at every integer t, thick line at t = 0), the channels with maximal and minimal t, and the
p-value of the TANOVA of the contrast. <i>Export table</i> writes all values per channel to a CSV file.
Pressing <i>Compute</i> records the call in the Python calls.</p>
<p>On a topographic test node the contrast is computed on <b>residuals</b>, which is pointed out by a warning
in the viewer. The effects removed by the preceding tests can remove a contrast partly or completely (e.g. a
contrast between the levels of a factor whose main effect has been removed). Ragu2 projects the contrast
weights through the removed effects: the share of the contrast that is not part of the removed effects is
shown in the result line, and a contrast that has been removed completely is refused with an error.</p>
<h2 class="what">What it does</h2>
<p>If both sides contain the same subjects, the contrast is <b>paired</b>: t-values are computed channel by
channel on the within-subject differences, and the TANOVA randomly flips the sign of each subject's
difference map. Otherwise it is <b>unpaired</b> (two-sample t-test with pooled variance; the TANOVA
shuffles subjects between the sides). Sides that share only some subjects are not allowed. The t-maps
describe where on the scalp the two sides differ; they are not corrected for the number of channels. The
TANOVA p-value (global dissimilarity of the two mean maps against its randomization distribution) is the
single test of whether the maps differ at all.</p>
<h2>References</h2>
<ul>
<li>Habermann M, Weusmann D, Stein M, Koenig T (2018). A student's guide to randomization statistics for
multichannel event-related potentials using Ragu. <i>Frontiers in Neuroscience</i>, 12, 355.</li>
<li>Koenig T, Kottlow M, Stein M, Melie-Garc&iacute;a L (2011). Ragu: a free tool for the analysis of EEG and
MEG event-related scalp field data using global randomization statistics. <i>Computational Intelligence
and Neuroscience</i>, 938925.</li>
</ul>
"""),
("Microstate analysis", 1, """
<h1>Microstate analysis</h1>
<h2>In Ragu2</h2>
<h3>Identify microstate maps</h3>
<p><i>Analyze &rarr; Identify Microstate Maps</i> on a data node. Under <i>Source of the maps</i>, choose
whether the maps are identified in the data or loaded from a file (see below). For identification:</p>
<ul>
<li><b>Factor combination</b>: the grand-mean ERPs of its cells are clustered (e.g. W1, W1 &times; B1, or
all data). Continuous factors contribute the mean &plusmn; the regression for one standard deviation.</li>
<li><b>Range of k</b>: maps are computed for every k in the range, with k-means (with restarts) or AAHC,
both polarity sensitive.</li>
<li><b>Time window</b>: only these time frames enter the clustering and the cross-validation. Maps are
ordered by their mean temporal centre of gravity.</li>
<li><b>Smoothing</b>: the labels can be smoothed in time: the window is the total width in which the labels
of neighbouring time points are counted; the Besag factor penalizes non-smooth label sequences.</li>
<li><b>Cross-validation</b>: in every run, the subjects are split at random into a learning and a test set
(each containing all groups of the categorical between factors used); the fit (mean spatial correlation
between data and assigned maps) is plotted against k for both sets. Choose the k where the fit of the test
set reaches its plateau.</li>
</ul>
<p>The maps form a <b>microstate maps node</b>. After the computation you choose the number of maps; all
map sets are kept and the number can be changed in the viewer. <i>Save maps...</i> in the viewer of a maps
node writes all its map sets as CSV text (see <i>Files produced by Ragu2</i>). Such files are loaded with
<i>Load maps from a file</i> in the <i>Identify Microstate Maps</i> dialog; loaded maps are checked against
the montage and reordered if needed; plain ASCII maps of Ragu (no labels) can be loaded as well.</p>
<h3>Microstate statistics</h3>
<p><i>Analyze &rarr; Microstate Statistics</i> on a maps node opens the effects dialog (with the filter),
plus the number of maps, the analysis window and the smoothing. Every effect creates a <b>statistics
node</b>; they form a cascade below a <i>Microstate statistics</i> information node.</p>
<p>The viewer shows the maps, and for every cell the GFP explained by the model as coloured areas (the GFP
of the assigned map scaled by its fit, in the colour of the class) with the GFP of the data as a black line;
the gap is the part of the GFP the model does not explain. Groups are shown in columns, conditions in rows.
For a statistics node, a table lists the p-values of all classes and features (onset, offset, duration,
AUC = area under the curve, COG = centre of gravity, mean GFP; green: below threshold). Click a p-value to
see that feature in every cell of the effect as a bar graph.</p>
<h3>Confidence intervals of the features</h3>
<p>Tick <i>Confidence intervals of the features (bootstrap)</i> in the Microstate Statistics dialog and set
the number of bootstrap samples (default 1000) and the confidence level (default 95%). For every cell of
every tested effect, class and feature, a bootstrap confidence interval is then computed and stored with
the statistics node. The bar graph of a feature shows the intervals as vertical lines with caps; the table
title says that intervals are available. <i>Export features...</i> in the display of a statistics node
writes a CSV table with one row per cell, class and feature: the observed value, the lower and upper bound
of the interval, the median of the bootstrap distribution, the fraction of bootstrap samples in which the
feature was defined, and the p-value of the effect. The settings (samples, level, seed) appear in the
information node; with a fixed seed in the Options, the intervals are reproducible.</p>
<h2 class="what">What it does</h2>
<p>A microstate analysis describes the ERP as a sequence of a few stable scalp field configurations. The
maps are found by clustering the grand-mean maps of the cells; every time frame of every cell is then
assigned to the map it correlates best with (polarity sensitive). For every class, six features are
derived from the assignment: onset, offset, duration, area under the GFP curve, centre of gravity and mean
GFP.</p>
<p>For every effect, the maps are fitted to the grand means of its cells, and the effect size of a feature
is its variance across cells after removing all lower-order effects (projection onto the effect's subspace
of the cell design). The null distribution uses the stored permutations of the factors of the effect, as
the TANOVA; the grand means are recomputed and refitted in every run. Features that are undefined in a cell
(class absent) give no value; p-values use the runs where the feature is defined. Continuous between
factors are tested with the leave-one-out approach of Ragu: jackknife pseudo-values n&middot;F(all) &minus;
(n&minus;1)&middot;F(without subject) are related to the predictor and the predictor is permuted.
Continuous within factors and combinations of continuous and categorical between factors are not
supported.</p>
<h3>Bootstrap confidence intervals: what they do</h3>
<p>The features are properties of grand means, so there is no subject-level value whose standard error
could be computed directly. Instead, the sampling variability of every feature is estimated with a
<b>nonparametric bootstrap over subjects</b> (Efron &amp; Tibshirani, 1993), as in Ragu:</p>
<ol>
<li>A bootstrap sample draws subjects with replacement, separately within every group, i.e. every
combination of the levels of the categorical between factors of the effect; every group keeps its size.
A drawn subject contributes all its conditions, so the within-subject structure is preserved.</li>
<li>In the bootstrap sample, the grand means of all cells are computed, the microstate maps are fitted to
them (with the same window and smoothing as the statistics), and the six features are extracted, exactly as
for the observed data.</li>
<li>After all samples, the interval of a feature is the <b>percentile interval</b> of its bootstrap
distribution: for a level of 95%, the 2.5th and the 97.5th percentile. Samples in which the feature is
undefined (the class does not occur in the cell, so it has no onset, offset, centre of gravity or mean GFP)
are left out; the exported table gives the fraction of samples in which the feature was defined. An
interval based on few defined samples is unreliable, and a class that often disappears from a cell is
itself an informative result.</li>
</ol>
<p>Points to keep in mind:</p>
<ul>
<li>The <b>maps are kept fixed</b>. The intervals describe the variability of the features given the maps,
not the uncertainty of the maps themselves (re-identifying the maps in every sample would change the
classes and make them incomparable across samples).</li>
<li>The intervals describe the precision of the features of each cell. They are <b>not a test</b> of
differences between cells: overlapping or non-overlapping intervals of two cells do not correspond to the
randomization test of the effect, which is the test to report. The intervals are not corrected for the
number of cells, classes and features.</li>
<li><b>Bias</b>: features that depend on the strength of the grand-mean field, above all the mean GFP, are
biased upwards in bootstrap samples. Duplicated subjects reduce the number of independent subjects in the
average, so less noise cancels and the GFP of the bootstrap grand mean is larger. The whole bootstrap
distribution is then shifted, and the observed value can lie near or below the lower bound. The bar graph
says so when this happens; the exported bootstrap median shows the size of the shift. Timing features
(onset, offset, duration, centre of gravity) and the area under the curve, which is based on the fit of the
maps, are much less affected.</li>
<li>Percentile intervals of features with few possible values (onset, offset and duration are multiples of
the sampling interval) are coarse.</li>
<li>Continuous between factors of an effect do not define cells; the intervals then refer to the cells of
the other factors (all subjects resampled together), as the features shown for such tests.</li>
</ul>
<p class="note">Ragu wrote such intervals to a text file (<code>RaguMSConfInterval</code>). Ragu2
computes them in the same way, with one correction: Ragu passed the percentiles to Matlab's
<code>prctile</code> as fractions (e.g. 0.025 and 0.975) although the function expects percent (2.5 and 97.5),
so both bounds of its intervals lay within the lowest 1% of the bootstrap distribution.</p>
<h2>References</h2>
<ul><li>Koenig T, Stein M, Grieder M, Kottlow M (2014). A tutorial on data-driven methods for statistically
assessing ERP topographies. <i>Brain Topography</i>, 27, 72-83.</li>
<li>Efron B, Tibshirani RJ (1993). <i>An Introduction to the Bootstrap</i>. New York: Chapman &amp; Hall.
(Bootstrap confidence intervals)</li>
<li>Murray MM, Brunet D, Michel CM (2008). Topographic ERP analyses: a step-by-step tutorial review.
<i>Brain Topography</i>, 20, 249-264.</li></ul>
"""),
# ======================================================================= views
("Views", 0, """
<h1>Views</h1>
<p>Every node has a viewer (double-click), and further views of its data are available by right-click.</p>
<h2>Views of a node's data</h2>
<table>
<tr><td><b>Show Results / Show Data</b></td><td>The node's own viewer (double-click): data viewer for data
nodes; parameters and notes for information nodes; results for test, TCT and microstate nodes.</td></tr>
<tr><td><b>View Data</b></td><td>The data viewer. For test nodes, a selector chooses the <i>input of the
test</i> (the data, or the residual of the previous test), the <i>residual after the test</i> (what the node
passes on) or the <i>removed effect</i> (what the model of the node accounts for).</td></tr>
<tr><td><b>Explained Variance</b></td><td>For test nodes: the share of variance explained by each effect
of the sequence (see <i>The explained variance view</i>).</td></tr>
<tr><td><b>Overall Statistics</b></td><td>For test nodes and TANOVA / GFP information nodes: global
effect, global count, AUC and duration threshold (computed on first use) with their randomization
distributions.</td></tr>
<tr><td><b>Show Design...</b></td><td>The design that applies to the node (from the nearest design node
above it), read only. Double-clicking a design node opens the design viewer (mean of selected design
cells).</td></tr>
<tr><td><b>Info...</b></td><td>Everything about a node: data, processing steps, design, analysis
parameters, notes.</td></tr>
</table>
<h2>Linked views</h2>
<p>All views are linked: selecting a latency (click) or an interval (drag) in one view moves the
selection in all others, and maps are updated. Shared options (<i>Duration threshold</i>, conditional mean
vs. effect maps) are linked as well; newly opened views take over the current selection. A view that is
already open is brought to the front instead of opened twice; recomputed results replace the old view.
Collapsing a branch of the tree closes the views of the nodes it hides.</p>
<h2>View menu</h2>
<table>
<tr><td><b>Arrange All</b></td><td>All views as separate windows of equal size, tiled in the results panel;
they can be moved, resized, minimized and closed individually, and are tiled again when windows open or
close.</td></tr>
<tr><td><b>Show as Tabs</b></td><td>One tab per view.</td></tr>
<tr><td><b>Close All</b></td><td>Closes all views.</td></tr>
</table>
<h2>Figure toolbar and maps</h2>
<p>Every figure has a toolbar: <i>Home</i> (original view), <i>Back / Forward</i> (through zoom and pan
states), <i>Pan</i> (drag to move, right-drag to scale), <i>Zoom</i> (drag a rectangle), <i>Subplots /
Axes</i> and <i>Save</i> (image or PDF). While pan or zoom is active, clicks do not select latencies.
Maps are seen from above, nose up, left is left; interpolation by biharmonic splines, red positive and blue
negative. Factor names are shown once as row / column headers, the panels carry the levels.</p>
"""),
("The data view", 1, """
<h1>The data view</h1>
<p>The data viewer is the viewer of data nodes, and is available for every other node by right-click
&rarr; <i>View Data</i>. As Ragu's data viewer, it shows a table of all subjects &times; conditions;
select one or several cells (subjects and conditions) and their mean is shown as a butterfly plot (all
channels) with its GFP (red). Click on the curves to show the map at that latency, drag to average an
interval; + / &minus; change the scale.</p>
<p>For a test node, the selector above the plot chooses which data are shown:</p>
<ul>
<li><b>Input of the test</b>: the data the test analysed (the data of the start node, normalized if the
test was normalized, or the residual of the previous test in a sequence).</li>
<li><b>Residual after the test</b>: the input minus the effect model, i.e. what this node passes on to the
nodes below it.</li>
<li><b>Removed effect</b>: the effect model itself, i.e. what the node accounts for. Its mean in a cell
is the effect map of the cell.</li>
</ul>
<p>For TCT, microstate and information nodes, the data viewer shows the data these analyses were
computed on.</p>
"""),
("The explained variance view", 1, """
<h1>The explained variance view</h1>
<p>Right-click a test node &rarr; <i>Explained Variance</i> plots, over time, the share of the total variance
of the sequence's input explained by each effect tested on the path to the node:</p>
<ul>
<li><b>Sequential</b> (Type I): as tested, each effect on the residual of the previous ones;</li>
<li><b>Type II</b>: each effect adjusted for all other effects that do not contain it;</li>
<li><b>Type III</b>: each effect adjusted for all other effects.</li>
</ul>
<p>For orthogonal (balanced) designs the three agree; differences show that effects share variance and the
order of a sequence matters. By default the total variance is the variance around the grand mean map (the
grand mean is not counted); <i>Include the grand mean in the total variance</i> adds it as a component of its
own (grey). A table lists the percentages of every effect, their sum and, if included, the grand mean at
the selected latency, or their mean over the selected interval; it follows the selection of all linked
views. For filtered tests, the variance of the filtered data is used.</p>
"""),
# ======================================================================= files
("Files produced by Ragu2", 0, """
<h1>Files produced by Ragu2</h1>
<h2>File menu</h2>
<table>
<tr><td><b>Open...</b></td><td>Replace the project in memory by a saved one (unsaved changes are pointed
out first).</td></tr>
<tr><td><b>Open Recent</b></td><td>The last ten projects opened or saved.</td></tr>
<tr><td><b>Close</b></td><td>Close the project in memory (unsaved changes are pointed out first) and start
an empty one.</td></tr>
<tr><td><b>Save</b> / <b>Save As...</b></td><td>Write the complete project (all nodes, designs,
permutations, results, notes, options and the Python call log) to one file.</td></tr>
</table>
<p>The title bar shows a <b>*</b> when there are unsaved changes.</p>
<h2>Project files (.mat)</h2>
<p>Projects are Matlab v5 <code>.mat</code> files with one structure <code>ragu2</code>:</p>
<pre>
s = load('project.mat');  r = s.ragu2;
r.format, r.version, r.saved      % 'Ragu2', file format version, date
r.ragu2_version                   % version of Ragu2 that saved the file
r.options                         % n_runs, threshold, seed, default window / averaging / normalization
r.log                             % Python calls (cell array of strings)
r.nodes{i}                        % one structure per node:
   .id, .name, .kind, .parent     % kind: 'raw', 'processed', 'design', 'analysis_run',
                                  %       'topographic_test', 'gfp_test', 'tct', 'microstate_maps',
                                  %       'microstate_stats'
   .created                       % date and time
   .ragu2_version                 % version of Ragu2 that computed the node (also shown by Info...)
   .params                        % parameters (analysis window, filter, notes, ...)
   .data                          % raw and processed nodes: subjects x conditions x time frames x channels
                                  % (design nodes use the data of their parent; not stored again)
   .dataset                       % imported data nodes: the data set; design nodes: the factors
   .results                       % analysis results
</pre>
<p>Parent / child relations are given by <code>parent</code> (the id of the parent node, empty for
top-level nodes).</p>
<h3>Data set (<code>nodes{i}.dataset</code> of an imported data node)</h3>
<pre>
subjects, conditions, filenames   % labels and imported files
delta_x, onset, unit              % time axis
montage                           % labels, xyz (unit vectors), theta / phi (Ragu convention)
</pre>
<h3>Design (<code>nodes{i}.dataset</code> of a design node)</h3>
<pre>
include                           % subjects included in the analyses
within{j}, between{j}             % factors: name, type, values, level labels,
   .permutations                  % within: 10000 x subjects x conditions; between: 10000 x subjects (1-based)
   .seed                          % seed of the permutations
</pre>
<h3>Results</h3>
<table>
<tr><td><b>analysis_run</b> (information node)</td><td><code>params</code>: analysis, terms (effects),
filter, sequential, window, frames, mean_interval, normalize, n_runs, threshold, seed (TCT), notes.</td></tr>
<tr><td><b>topographic_test</b>, <b>gfp_test</b></td><td><code>params.term</code>, <code>.filter</code>,
<code>.window</code>, <code>.time</code>; <code>results.p</code> and <code>.es</code> (time frames),
<code>.es_dist</code> (runs &times; time frames; row 1 = observed), <code>.cell_maps</code> (cells &times;
time frames &times; channels), <code>.cell_labels</code>, <code>.df_within</code>, <code>.df_between</code>,
<code>.ss</code>, <code>.ss_input</code>, <code>.overall</code> (after Overall Statistics).</td></tr>
<tr><td><b>tct</b></td><td><code>results.p</code> and <code>.gfp</code> (groups &times; condition cells &times;
time frames), <code>.hit_count_p</code>, <code>.critical_duration</code>, <code>.group_labels</code>,
<code>.cell_labels</code>, <code>.group_members</code>, <code>.cell_members</code>, <code>.seed</code>.</td></tr>
<tr><td><b>microstate_maps</b></td><td><code>results.microstates.map_sets{j}</code> (<code>k</code>,
<code>maps</code>: k &times; channels), <code>.selected_k</code>, <code>.xval</code>, <code>.params</code>.</td></tr>
<tr><td><b>microstate_stats</b></td><td><code>results.tests{1}</code>: <code>p</code> and <code>es</code>
(classes &times; features), <code>es_dist</code> (runs &times; classes &times; features),
<code>cell_features</code> (cells &times; classes &times; features), <code>features</code>,
<code>cell_labels</code>, <code>term</code>, <code>maps</code>; with confidence intervals
<code>ci</code>: <code>lower</code>, <code>upper</code>, <code>median</code>, <code>defined</code> (cells &times;
classes &times; features), <code>n_boot</code>, <code>level</code>, <code>seed</code>.</td></tr>
</table>
<p>Fields ending in <code>__t</code> / <code>__it</code> hold type information for Python and can be
ignored in Matlab. Test nodes do not store their residual; Ragu2 recomputes it when needed.</p>
<h2>Python scripts (.py)</h2>
<p>Every step done in the GUI is recorded as a call of the <code>ragu2.Project</code> class in the
<i>Python calls</i> window; <i>Copy</i> copies them, <i>Save script...</i> writes a complete script that
repeats the analysis with identical results (the seeds used are part of the calls). Example:</p>
<pre>
from math import nan
from ragu2 import Project

prj = Project()
prj.import_data(directory='/data/oddball', mask='*_std.txt', conditions=['std', 'dev'])
prj.set_data_properties('N1', sampling_interval=2.0, onset=-100.0, unit='ms')
prj.set_montage('N1', '/data/oddball/montage.xyz', axis_order='LR-AP-SI', flip=[False, False, False])
prj.filter_data('N1', low_cut=1.0, high_cut=30.0, order=4, notch=None)
prj.add_design('N2', within=[{'name': 'Stimulus', 'type': 'categorical', 'values': [1.0, 2.0]}],
               between=[{'name': 'Group', 'type': 'categorical', 'values': [1.0]*10 + [2.0]*10}],
               seed=123)
prj.set_options(n_runs=5000, threshold=0.05, seed=None)
prj.run_tct('N3', between=['Group'], within=None, seed=7)
prj.run_tests('N3', [['Stimulus'], ['Group'], ['Stimulus', 'Group']], domain='topographic',
              window_start=0, window_end=400, normalize=True)
prj.save('/data/oddball/results.mat')
</pre>
<p>Nodes are addressed by their ids (N1, N2, ...; see <i>Info...</i>). Results are in
<code>prj.node(id).results</code>, data in <code>prj.node(id).data</code> and residuals in
<code>prj.residual(id)</code>. Data held in arrays can be added with
<code>prj.import_array(data, subjects, conditions, delta_x, onset)</code>. Start the program with
<code>python -m ragu2</code>, optionally followed by a project file.</p>
<h2>Microstate maps (.csv)</h2>
<p>Text files that hold the maps of all k, one block per k: a line <code># k = 4</code>, a header line
<code>Class,Fp1,Fp2,...</code> with the channel labels, then one line per map.</p>
<h2>Microstate feature tables (.csv)</h2>
<p><i>Export features...</i> of a microstate statistics node writes one row per cell, class and feature:
effect, cell, class, feature, unit, observed value, and, if computed, the bootstrap interval, the bootstrap
median and the fraction of samples in which the feature was defined, followed by the p-value of the
effect.</p>
<h2>Contrast tables (.csv)</h2>
<p><i>Export table</i> of a contrast writes one row per quantity and one column per channel: mean of the
positive and negative side, difference, t of both sides against zero and t of the contrast; a last row
gives paired / unpaired, degrees of freedom, TANOVA p, runs and the window.</p>
<h2>Figures</h2>
<p>The <i>Save</i> button of every figure toolbar writes the figure as PNG, SVG or PDF.</p>
"""),
# ======================================================================= misc
("Updates", 0, """
<h1>Help &rarr; Check for Updates</h1>
<p>Compares the installed version (Help &rarr; About) with the latest version of Ragu2 on GitHub
(<a href="https://github.com/ThomasKoenigBern/ragu2">github.com/ThomasKoenigBern/ragu2</a>): the newest
<i>release</i>, or, while no release has been published, the version in <code>ragu2/__init__.py</code> of
the main branch. If a newer version exists, its release notes are shown and <i>Install update</i>
installs it:</p>
<ul>
<li>if Ragu2 runs from a git working copy (installed with <code>git clone</code> and
<code>pip install -e .</code>): <code>git pull --ff-only</code> in that folder, followed by
<code>pip install -e .</code> if <code>pyproject.toml</code> changed. The update stops if the working copy
has local changes that conflict; commit or discard them first;</li>
<li>otherwise: <code>pip install --upgrade</code> from the source archive of the release, into the Python
environment Ragu2 runs in.</li>
</ul>
<p>The messages of git / pip are shown in the dialog. Afterwards, <i>Restart Ragu2</i> closes the program
(asking to save unsaved changes) and starts the new version. The check needs an internet connection;
GitHub allows 60 checks per hour from one network address.</p>
"""),
("How to cite", 0, """
<h1>How to cite</h1>
<p>Please cite the papers that describe the methods you used:</p>
""" + references_html() + """
<p>The welcome window with these references is shown when a new version of Ragu2 is started for the first
time; once acknowledged, it is not shown again until the next version. Help &rarr; About lists the
references as well.</p>
"""),
("References", 0, """
<h1>References</h1>
<ul>
<li>Efron B, Tibshirani RJ (1993). <i>An Introduction to the Bootstrap</i>. New York: Chapman &amp; Hall.</li>
<li>Habermann M, Weusmann D, Stein M, Koenig T (2018). A student's guide to randomization statistics for
multichannel event-related potentials using Ragu. <i>Frontiers in Neuroscience</i>, 12, 355.</li>
<li>Koenig T, Melie-Garc&iacute;a L, Stein M, Strik W, Lehmann C (2008). Establishing correlations of scalp
field maps with other experimental variables using covariance analysis and resampling methods.
<i>Clinical Neurophysiology</i>, 119(6), 1262-1270.</li>
<li>Koenig T, Kottlow M, Stein M, Melie-Garcia L (2011). Ragu: a free tool for the analysis of EEG and
MEG event-related scalp field data using global randomization statistics. <i>Computational
Intelligence and Neuroscience</i>, 938925.</li>
<li>Koenig T, Melie-Garcia L (2010). A method to determine the presence of averaged event-related fields
using randomization tests. <i>Brain Topography</i>, 23, 233-242.</li>
<li>Koenig T, Stein M, Grieder M, Kottlow M (2014). A tutorial on data-driven methods for statistically
assessing ERP topographies. <i>Brain Topography</i>, 27, 72-83.</li>
<li>Murray MM, Brunet D, Michel CM (2008). Topographic ERP analyses: a step-by-step tutorial review.
<i>Brain Topography</i>, 20, 249-264.</li>
</ul>
<p>Ragu2 is distributed under the terms of the GNU Affero General Public License v3.</p>
"""),
]


class HelpDialog(QtWidgets.QDialog):
    def __init__(self, parent=None, topic: str | None = None):
        super().__init__(parent)
        self.setWindowTitle("Ragu2 help")
        self.resize(1000, 720)
        self.setWindowFlag(QtCore.Qt.WindowMaximizeButtonHint, True)
        lay = QtWidgets.QHBoxLayout(self)
        split = QtWidgets.QSplitter()
        lay.addWidget(split)
        left = QtWidgets.QWidget()
        ll = QtWidgets.QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Search...")
        self.search.textChanged.connect(self._filter)
        ll.addWidget(self.search)
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.items = []
        section = None
        for i, (t, level, _) in enumerate(TOPICS):
            it = QtWidgets.QTreeWidgetItem([t])
            it.setData(0, QtCore.Qt.UserRole, i)
            if level == 0 or section is None:
                self.tree.addTopLevelItem(it)
                section = it
                f = it.font(0)
                f.setBold(True)
                it.setFont(0, f)
            else:
                section.addChild(it)
            self.items.append(it)
        self.tree.expandAll()
        ll.addWidget(self.tree)
        split.addWidget(left)
        self.browser = QtWidgets.QTextBrowser()
        from .icons import KIND_LABEL, node_icon
        for kind in KIND_LABEL:
            self.browser.document().addResource(QtGui.QTextDocument.ImageResource,
                                                QtCore.QUrl(f"icon:{kind}"),
                                                node_icon(kind).pixmap(22, 22).toImage())
        self.browser.setOpenExternalLinks(True)
        split.addWidget(self.browser)
        split.setSizes([260, 740])
        self.tree.currentItemChanged.connect(lambda it, _p: self._show(it.data(0, QtCore.Qt.UserRole)
                                                                       if it is not None else -1))
        idx = next((i for i, (t, _, _) in enumerate(TOPICS) if t == topic), 0)
        self.tree.setCurrentItem(self.items[idx])

    def _show(self, i):
        if 0 <= i < len(TOPICS):
            self.browser.setHtml(CSS + TOPICS[i][2])
            q = self.search.text().strip()
            if q:
                self.browser.find(q)

    def _filter(self, text):
        q = text.strip().lower()
        hit = [not q or q in (t + body).lower() for t, _, body in TOPICS]
        for i, (t, level, _) in enumerate(TOPICS):
            it = self.items[i]
            if level == 0:
                kids = [self.items.index(it.child(c)) for c in range(it.childCount())]
                it.setHidden(not (hit[i] or any(hit[k] for k in kids)))
            else:
                it.setHidden(not hit[i])
