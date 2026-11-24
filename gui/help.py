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
</style>
"""

TOPICS = [
("Overview", """
<h1>Ragu2</h1>
<p>Ragu2 computes randomization statistics on event-related potential (ERP) map series. It is a
re-implementation and extension of the Matlab program <i>Ragu</i> (Koenig et al., 2011). Ragu2 tests
whether experimental factors affect the scalp field <b>topography</b> (TANOVA logic), the
<b>strength</b> of the field (GFP tests), and whether a condition elicits a <b>consistent</b> topography
across subjects (topographic consistency test, TCT).</p>
<h2>The main window</h2>
<ul>
<li><b>Tree view</b> (left): the data held in memory. Each import creates a top-level node; preprocessing
and analysis steps create child nodes. Double-click a node to show its results, right-click for further
options. The icons show the node type:
<table cellspacing=3>
<tr><td><img src="icon:raw"></td><td>imported (raw) data</td>
<td><img src="icon:processed"></td><td>processed data (filter, baseline)</td></tr>
<tr><td><img src="icon:topographic_test"></td><td>topographic test (TANOVA)</td>
<td><img src="icon:gfp_test"></td><td>GFP test</td></tr>
<tr><td><img src="icon:tct"></td><td>topographic consistency test</td>
<td><img src="icon:microstate_maps"></td><td>microstate maps</td></tr>
<tr><td><img src="icon:microstate_stats"></td><td>microstate statistics</td><td></td><td></td></tr>
</table>
The icons are read from the folder <code>ragu2/gui/icon_files</code> (one file per node type, named
<code>raw</code>, <code>processed</code>, <code>topographic_test</code>, <code>gfp_test</code>, <code>tct</code>,
<code>microstate_maps</code>, <code>microstate_stats</code>; a <code>.png</code> file is used before the
<code>.svg</code> file) and can be edited with any image editor; changes appear after a restart.
<code>python -m ragu2.gui.icons</code> recreates missing files from the built-in drawings.</li>
<li><b>Python calls</b> (below the tree): every step done in the GUI is recorded as a Python call. The
complete list reconstructs the analysis (<i>Save script...</i>). See <i>Scripting</i>.</li>
<li><b>Result panel</b> (right): tabbed windows with data and results. Tabs can be moved and closed.</li>
</ul>
<h2>A typical analysis</h2>
<ol>
<li><i>Data &rarr; Import &rarr; Import data...</i>: read the ERP files.</li>
<li><i>Data &rarr; Import &rarr; Data properties...</i>: sampling interval and latency of the first frame.</li>
<li><i>Data &rarr; Import &rarr; Montage...</i>: electrode positions (needed for maps).</li>
<li>Optionally <i>Data &rarr; Process</i>: filter and/or baseline correction (creates child nodes).</li>
<li><i>Design &rarr; Within design...</i> and <i>Between design...</i>: define the factors.</li>
<li><i>Analysis and Results &rarr; Options...</i>: number of randomization runs, normalization, window.</li>
<li><i>Topographic consistency...</i>: check that the maps are consistent across subjects.</li>
<li><i>Topographic tests...</i> / <i>GFP tests...</i>: choose the effects to test (each creates its own node) and optionally filter the data by levels of unmodelled factors.</li>
<li><i>Overall stats</i>: corrections for multiple testing across time.</li>
<li>Optionally: <i>Contrasts (t-maps)</i> for specific comparisons, the microstate items (<i>Identify / Load / Save
microstate maps</i>, <i>Microstate statistics</i>) for the segmentation of the ERPs into microstates (maps node) and their statistics (statistics nodes).</li>
<li><i>File &rarr; Save</i>: store everything in a Matlab-readable file.</li>
</ol>
"""),
("File menu and file format", """
<h1>File menu</h1>
<table>
<tr><td><b>Save</b></td><td>Writes the complete content of the memory (all nodes, designs, permutations,
results, options and the Python call log) to the file it was loaded from or last saved to. If there is no
such file, a file name is asked for.</td></tr>
<tr><td><b>Save as...</b></td><td>Asks for a new file name and saves.</td></tr>
<tr><td><b>Load...</b></td><td>Replaces the memory by the content of a Ragu2 file. Unsaved changes are
pointed out before.</td></tr>
<tr><td><b>Recent files</b></td><td>The last ten projects loaded or saved; choose one to load it (the full path
is shown as tooltip and in the status bar). Files that no longer exist are marked and removed from the
list when chosen; <i>Clear list</i> empties it.</td></tr>
<tr><td><b>Exit</b></td><td>Quits; unsaved changes are pointed out before.</td></tr>
</table>
<p>The title bar shows a <b>*</b> when there are unsaved changes.</p>
<h2>File format</h2>
<p>Projects are Matlab v5 <code>.mat</code> files containing one structure <code>ragu2</code>:</p>
<pre>
s = load('project.mat');  r = s.ragu2;
r.options                         % randomization options
r.log                             % Python calls (cell array of strings)
r.nodes{1}.name, r.nodes{1}.kind  % 'raw', 'processed', 'topographic_test', 'gfp_test'
r.nodes{1}.data                   % subjects x conditions x time frames x channels
r.nodes{1}.dataset.subjects       % subject labels
r.nodes{1}.dataset.conditions     % condition labels
r.nodes{1}.dataset.within{1}      % within factor: name, type, values, level labels
r.nodes{1}.dataset.within{1}.permutations   % 10000 x subjects x conditions (1-based)
r.nodes{1}.dataset.between{1}.permutations  % 10000 x subjects (1-based)
r.nodes{1}.dataset.montage        % labels, xyz (unit vectors), theta / phi (Ragu convention)
r.nodes{3}.results.p              % p-values over time of a test node
r.nodes{3}.results.es_dist        % effect sizes of all randomization runs (runs x time)
</pre>
<p>Fields ending in <code>__t</code> / <code>__it</code> hold type information for Python and can be
ignored in Matlab. Parent / child relations are given by <code>nodes{i}.parent</code> (node id).
Test nodes do not store their residual data; Ragu2 recomputes it when needed.</p>
"""),
("Importing data", """
<h1>Data &rarr; Import &rarr; Import data</h1>
<p>Ragu2 reads ASCII files that contain one ERP each (one subject, one condition). By default, every
row of a file is a time frame and every column a channel; check <i>transpose</i> if the files hold
channels in rows. Columns may be separated by blanks, tabs, commas or semicolons.</p>
<h2>Files identified by a mask and condition tags</h2>
<p>This is the method of Ragu's <code>SlurpData</code>. The <b>file mask</b> is a wildcard that selects
the files of <i>one</i> condition across all subjects, e.g. <code>*_Std.txt</code>. The <b>condition
tags</b> are substrings of the file names that differ between conditions, e.g. <code>Std</code> and
<code>Dev</code>. For every file found with the mask, the condition tag is replaced by each tag to find
the files of the other conditions. Example: with files <code>S01_Std.txt, S01_Dev.txt, S02_Std.txt, ...</code>,
use mask <code>*_Std.txt</code> and tags <code>Std</code>, <code>Dev</code>. Matching ignores case.</p>
<h2>Files listed in a table</h2>
<p>An Excel (.xlsx) or CSV file whose first row contains the condition names and every further row the
file names of one subject (Ragu's <code>SlurpDataFromExcel</code>). Empty cells are missing data.</p>
<h2>Options</h2>
<ul>
<li><b>Average reference</b>: the mean across channels is subtracted from every map (recommended; all
topographic analyses assume average-referenced data).</li>
<li><b>Missing files allowed</b>: missing ERPs are set to NaN. Subjects with missing data are left out of
tests that need the missing condition.</li>
</ul>
<p>The data are held as <i>subjects &times; conditions &times; time frames &times; channels</i>.
All import parameters are stored with the data node (see <i>Info</i>). Importing creates a new top-level
node; several data sets can be held in memory.</p>
<h2>Data properties</h2>
<p><i>Data &rarr; Import &rarr; Data properties</i> defines the time axis: the <b>sampling interval</b>
(e.g. 2 ms for 500 Hz) and the <b>latency of the first time frame</b> (e.g. -100 ms). The unit is used for
labels; filtering needs ms or s.</p>
<h2>Montage</h2>
<p><i>Data &rarr; Import &rarr; Montage</i> defines electrode positions, needed to display maps.</p>
<ul>
<li><b>.xyz / .sxyz</b> text files as used by Ragu: a header line with the number of channels, then one
line per channel with x, y, z and the label. As in Ragu, the dialog lets you set which column holds
which axis and their directions; the top and side views show the result (nose up).</li>
<li><b>.mat</b> files with a Ragu / BrainVision Analyzer <code>Channel</code> structure
(Name with Theta / Phi / Radius or CoordsTheta / CoordsPhi / CoordsRadius). The structure may
also be a field of another variable, e.g. the <code>rd.Channel</code> of a Ragu data file. EEGLAB
<code>chanlocs</code> (labels with X / Y / Z or sph_theta / sph_phi, also inside an <code>EEG</code>
structure) and Matlab v7.3 files are read as well. Channels without coordinates are looked up in
the 10-5 system by their name; if this fails, they are left out of the maps. If a file cannot be
used, the dialog states why.</li>
<li><b>Labels</b>: standard 10-5 system positions are looked up for channel labels such as Fp1, Cz,
PO8 (typed in or read from a text file).</li>
</ul>
<p>The montage must have as many channels as the data, in the same order.</p>
"""),
("Preprocessing", """
<h1>Data &rarr; Process</h1>
<p>Processing creates a new child node of the selected data node; the original data are kept. The same
data can have several processed versions (e.g. different filters), and processed data can be processed
further (e.g. baseline correction after filtering).</p>
<h2>Filter</h2>
<p>A Butterworth IIR filter, specified by the low cut and/or high cut frequency (-3 dB, i.e. half power),
the filter order, and an optional notch (e.g. 50 Hz). As in Ragu, the filter is applied forward and
backward (zero phase), so the effective attenuation at the cut-off frequencies is -6 dB. A band-pass
needs an even order. The dialog shows the power response.</p>
<p class="note">Data cannot be filtered twice: filtering is disabled if the data have already been
filtered at any earlier step.</p>
<h2>Baseline correction</h2>
<p>The mean of the chosen latency window is subtracted from each channel of each ERP.</p>
<h2>Info</h2>
<p>Lists the import parameters and all processing steps that lead to the selected node.</p>
<p class="note">Processing is disabled for nodes that have analysis (test) subnodes.</p>
"""),
("Designs", """
<h1>Design menu</h1>
<p>Ragu2 allows any number of within- and between-subject factors. Factors are defined per data set
(top-level node) and are shared by all its processed versions.</p>
<h2>Within design</h2>
<p>A table with one row per condition and one column per factor. Enter the level of every condition;
conditions with the same level are combined, empty cells exclude a condition from tests involving the
factor. <i>Fill factorial design</i> creates crossed factors from the condition order (e.g. 2 x 3).</p>
<h2>Between design</h2>
<p>A table with one row per subject. Unchecking <i>Include</i> removes a subject from all analyses (e.g.
outliers); empty cells exclude the subject from tests of that factor. Values can be
<ul><li>typed in (or assigned to selected cells with <i>Set selected cells</i>),</li>
<li>loaded from a text file with one value per subject (as in Ragu),</li>
<li>imported from an Excel / CSV table (as in Ragu): select the column with the subject codes and the
columns with the variables. The first <i>n</i> characters of the code are compared with the file name
of the subject's first condition (or the subject label). Text categories (e.g. "male", "female") are
coded 1, 2, ... and keep their text as level labels.</li></ul></p>
<h2>Factor types</h2>
<ul><li><b>Categorical</b>: values are level codes; level labels can be edited.</li>
<li><b>Continuous</b>: values are at least rank scaled (e.g. age, reaction time, symptom scores). The
effect is the covariance map of the data with the (standardized) predictor.</li></ul>
<p>Both types can be combined in any interaction.</p>
<h2>Association between factors</h2>
<p>The dialogs show the first canonical correlation between every pair of factors (for two continuous
factors, the absolute Pearson correlation). 0 means orthogonal factors. Non-orthogonal factors share
variance, so the order of the tests matters (see <i>Topographic tests</i>).</p>
<h2>Permutations</h2>
<p>When a design is accepted, 10000 random permutations are generated and stored for every factor. A
permutation of a factor changes <b>only that factor</b>; every observation keeps its values of all other
factors:</p>
<ul>
<li><b>Within factors</b>: in each subject, the levels (distinct values) of the factor are randomly
relabelled, consistently across the cells of the other within factors. Example: in a 2 &times; 2 design
(W1, W2), a W1 permutation either leaves a subject's data as they are or swaps W1 = 1 and W1 = 2 at
both levels of W2.</li>
<li><b>Between factors</b>: subjects are shuffled only among subjects with the same levels of the other
categorical between factors. Continuous between factors (one value per subject) cannot form such groups,
so permutations of other factors do not keep them fixed.</li>
</ul>
<p>A test of an interaction combines the permutations of its factors. Every permutation used for an
interaction is therefore reachable from permutations of the single factors (in the 2 &times; 2 example,
each subject's data are either left as they are, W1-swapped, W2-swapped or both); this corresponds to
Ragu's option to prevent factor crossing. If a within factor is not fully crossed with the other within
factors (missing or unequally filled cells), its levels cannot be relabelled consistently; the conditions
are then shuffled within the cells of the other factors, and the program says so. Excluded conditions /
subjects are never moved. When a test uses only part of the units (e.g. subjects with missing data), the
stored permutations are restricted to these units by following their cycles, which keeps this
structure. All tests use the stored permutations, so results are reproducible. Changing a design
deletes existing analysis nodes (you are asked first).</p>
<p class="note">With few subjects, the number of distinct permutations can be small (e.g. 2<sup>n</sup>
for a two-level within factor and n subjects), which limits the smallest attainable p-value.</p>
"""),
("Options", """
<h1>Analysis and Results &rarr; Options</h1>
<table>
<tr><td><b>Randomization runs</b></td><td>Number of runs including the observed data (default 5000,
maximum 10001 given 10000 stored permutations). The smallest possible p-value is 1 / runs.</td></tr>
<tr><td><b>Normalize to GFP = 1</b></td><td>Every map is divided by its GFP before topographic tests, so
that only topographic differences (not differences in strength) are tested. GFP tests always use the
non-normalized data.</td></tr>
<tr><td><b>p threshold</b></td><td>Used for significance displays, the TCT, hit counts and the duration
statistics.</td></tr>
<tr><td><b>Analysis window</b></td><td>Latency range analysed (default: whole epoch).</td></tr>
<tr><td><b>Average across window</b></td><td>Averages the data across the window and tests the
average only (one test instead of one test per time frame).</td></tr>
</table>
<p>The options in effect are stored with every result.</p>
"""),
("Topographic consistency", """
<h1>Topographic consistency test (TCT)</h1>
<p>The TCT (Koenig &amp; Melie-Garcia, 2010) tests, for every condition and time frame, whether the mean
map across subjects is stronger than expected if the subjects' maps were unrelated. The statistic is the
GFP (standard deviation across channels) of the mean map. Its null distribution is obtained by randomly
shuffling the channels of every subject independently. p is the proportion of runs with a GFP at least
as large as the observed one.</p>
<p>A consistent topography is a prerequisite for the interpretation of TANOVA results: if the maps of a
condition are not consistent, a significant TANOVA may reflect differences in consistency rather than
different sources.</p>
<p><b>Stratification.</b> The dialog offers every stratification the design permits:</p>
<ul>
<li><i>Groups</i>: any combination of the categorical between subject factors; the test is computed
separately for every combination of their levels (no factor selected: all included subjects form one
group). Continuous between factors cannot define groups.</li>
<li><i>Conditions</i>: every condition separately; every combination of the levels of the selected
within factors, the conditions belonging to a combination being averaged in every subject before the
test; or all conditions averaged per subject. Conditions with a missing value of a selected within factor
are left out.</li>
</ul>
<p>The dialog shows the resulting number of groups (with their sizes) and condition cells. The test can be
run on a data node or on a topographic test node; in the latter case it tests the <b>residual</b> after
that test (e.g. whether consistent topographies remain once an effect has been removed). Every run creates
a new <b>TCT node</b> below the node that provided the data, named after its stratification; with a TCT node
selected, the menu entry runs a new TCT on its parent. Double-click the TCT node to display the results
(one row per condition cell, one column per group): grey bars show p-values, the black line the GFP of the mean map, green periods
consistent maps. The duration threshold shows only consistent periods that last longer than the
critical duration found in the randomization runs. Click a curve to show the map (drag to average an interval). <i>Map</i> switches between the mean map
and the <b>t-map</b>: the one-sample t-value of every channel across the subjects of the group, computed on
the data averaged over the selected interval. t-maps use a constant colour scale (<i>t scale</i>, shared
with the contrast displays) and contour lines at every integer t.</p>
"""),
("Topographic tests", """
<h1>Topographic tests (TANOVA logic)</h1>
<h2>The effects dialog</h2>
<p>Topographic tests, GFP tests and microstate statistics use the same dialog. It lists all factors and
all their combinations (interactions), within and between factors alike. <b>Tick</b> any number of them
(<i>All</i> / <i>None</i> tick or clear the whole list; double-click toggles an entry). The ticked effects
appear on the right in the order of the new nodes, which <i>Up</i> / <i>Down</i> change. <b>Every
effect creates its own node.</b></p>
<h2>Information node</h2>
<p>Every call creates an <b>information node</b> named <i>TANOVA</i>, <i>GFP</i> or <i>Microstate
statistics</i> (followed by the filter, if any, e.g. <i>TANOVA [Day=1]</i>), with the nodes of the tested
effects below it, named by their effect only. Double-click the information node to see the analysed
effects in their order, the node structure, the filter with the conditions and subjects used, the levels
of the modelled factors, the randomization options and the minimal p of every result. To continue a
sequence, select the last test node and start new tests; selecting the information node starts the
tests from the node it belongs to.</p>
<h2>Filter</h2>
<p>Factors that are not part of any ticked effect can be used as <b>filters</b>: untick levels to restrict
the analysis to the remaining levels. With a Day &times; Condition design, for example, tick only
<i>Condition</i> and untick <i>Day 2</i> to test Condition on the data of Day 1 only. Within factors
remove conditions, between factors remove subjects. The stored permutations are restricted to the kept
conditions / subjects, so the result equals that of a data set that contains only these data. The
filter is shown in the node name (e.g. <i>TANOVA: Condition [Day=1]</i>) and in the node information.
Factors of a ticked effect cannot be filtered; continuous factors have no levels to filter.</p>
<p>Tests started from a filtered test node keep its filter (it can be narrowed, not widened), and the
filtered factor cannot be tested there. The explained-variance display of a filtered test uses the
variance of the filtered data.</p>
<h2>Sequence or separate nodes</h2>
<p><b>Sequence</b> (default): the tests run one after the other. The first test runs on the data of the
selected node (normalized if requested); every following test runs on the <b>residual</b> of the previous
one, i.e. the data with the model of the previous effect removed. The first test node is attached to the
information node, every further one below the previous test, so the tree shows the sequence. For example, with within factors W1, W2 and between factors
B1, B2 one may test W1, then W2, then W1 &times; W2, then W1 &times; B1, and so on. A new sequence can be
started from any test node to continue with its residual.</p>
<p><b>Separate</b>: every effect is tested on the data (or residual) of the selected node, and the new
nodes are siblings below the information node.</p>
<p>The dialog warns if an effect has already been tested further up the tree (on the same filtered data),
or if, in a sequence, a lower-order effect is tested after an interaction that contains it.</p>
<h2>What is tested</h2>
<p>For a combination of factors, the data are projected onto the space of the <i>pure</i> effect: the
space of all cell means of the factors involved, orthogonal to the grand mean and to all lower-order
effects (main effects of an interaction). For balanced designs this is the usual ANOVA decomposition;
for continuous factors it is the covariance map. The <b>effect size</b> is the root mean square of this
effect model across all observations and channels (the "global field power of the effect"). For a
categorical factor with two levels it equals the effect size of Ragu's TANOVA.</p>
<p>The null distribution is obtained from the stored permutations of the factors involved: within factors
shuffle the conditions within each subject, between factors shuffle the subjects. p at each time frame is
the proportion of randomization runs with an effect size at least as large as the observed one.</p>
<h2>Results display</h2>
<p>Double-click a test node. Left: the effect size over time (with the range of the randomization runs)
and the p-value (grey: not significant, green: significant). Click to select a time point, drag to select
an interval, double-click to select the whole significant period. Right: the maps of every cell of the
effect at the selected latency, and a multidimensional scaling (MDS) of these maps with the maps that
correspond to the ends of the MDS axes, as in Ragu. <i>Show</i> selects
<ul><li><b>Conditional mean maps</b> (default): the mean maps of the cells, computed on the data of the
data node the test sequence starts from &ndash; not normalized, even if the test used normalized maps;
for continuous predictors, the cell mean &plusmn; the regression map for one standard deviation.</li>
<li><b>Effect maps</b>: the part of the test's input explained by the tested effect (the model removed
by the test). These sum to zero across cells and span at most as many independent maps as the effect
has degrees of freedom (shown in the selection line). An effect with <b>one degree of freedom</b> &ndash; a
factor with two levels, or an interaction of two-level factors &ndash; therefore has only one effect map:
all cells show this map with a positive or negative sign (and, in unbalanced designs, a different weight).
This is a property of the effect, not of the data; the conditional mean maps show the differences between
the cells.</li></ul>
The MDS is always computed on the conditional mean maps (centred across cells). Dimensions without
variance (e.g. only two cells) are shown without axis maps. <i>Duration threshold</i> shows only significant periods longer than the critical
duration (see <i>Overall stats</i>).</p>
<h2>Explained variance</h2>
<p>Right-click a test node &rarr; <i>Explained variance</i> plots, over time, the share of the total
variance of the chain's input explained by each effect tested on the path to the node:
sequential (Type I: as tested on the residuals), Type II (each effect adjusted for all others that do
not contain it) and Type III (each effect adjusted for all others). For orthogonal designs the three
agree. By default, the total variance is the variance around the grand mean map
(the mean across all subjects and conditions), i.e. the grand mean is not counted. <i>Include the grand
mean in the total variance</i> adds the grand mean as a component of its own (grey). A table next to the
plots lists the percentages of every effect, their sum and, if included, the grand mean at the selected
latency, or their mean over the selected interval; it follows the cursor of all linked displays.</p>
"""),
("GFP tests", """
<h1>GFP tests</h1>
<p>GFP tests follow exactly the logic of the topographic tests, but run on the global field power of
every (non-normalized) map, i.e. they test the strength of the field independently of its topography.
Sequences of GFP tests create their own chain of nodes; topographic and GFP tests cannot be mixed in
one chain. The result display shows the GFP effect per cell as a bar graph instead of maps.</p>
"""),
("Overall stats", """
<h1>Overall statistics</h1>
<p>Testing every time frame raises the problem of multiple testing. As in Ragu, the randomization runs
themselves provide overall tests across the analysis window. Select a test node (or a data node to
include all tests below it) and choose <i>Analysis and Results &rarr; Overall stats</i>:</p>
<table>
<tr><td><b>Global effect</b></td><td>Mean effect size across the window, compared to the same mean in
every randomization run.</td></tr>
<tr><td><b>Global count</b></td><td>Number of time frames with p below threshold, compared to the counts
obtained when every randomization run is treated as data.</td></tr>
<tr><td><b>AUC</b></td><td>&minus;2 &times; mean log p across the window (area under the p-curve),
compared to its randomization distribution.</td></tr>
<tr><td><b>Duration threshold</b></td><td>The distribution of the durations of periods with p below
threshold across all randomization runs gives the critical duration that is exceeded by chance in only
threshold &times; 100% of the periods. Significant periods longer than this are listed.</td></tr>
</table>
<p>The results are stored with the test nodes and shown as a table with the randomization
distributions.</p>
"""),
("Tree and results panel", """
<h1>Working with the tree</h1>
<p>Displays open in the results panel. If a display is already open, it is brought to the front
instead of opening a second copy; recomputed results (e.g. a new TCT) replace the old display.</p>
<h2>Linked displays</h2>
<p>All displays are linked: selecting a latency (click) or an interval (drag) in one display moves the
cursor / selection in all other displays (TANOVA and GFP results, TCT, data viewer, explained variance),
and maps are updated accordingly. Display options shared by several displays are linked as well: the
<i>Duration threshold</i> switch (TANOVA, GFP and TCT results) and the choice between conditional mean maps and
effect maps. Newly opened displays take over the current selection and options.</p>
<h2>View menu</h2>
<table>
<tr><td><b>Arrange all</b></td><td>Shows all displays as separate windows of equal size, tiled in the
results panel, so that they can be compared. The windows can be moved, resized, minimized and closed
individually; when windows are opened or closed, or the panel changes size, the windows are tiled
again. Windows smaller than their content get scroll bars.</td></tr>
<tr><td><b>Show as tabs</b></td><td>Returns to one tab per display.</td></tr>
<tr><td><b>Close all</b></td><td>Closes all tabs / windows.</td></tr>
</table>
<ul>
<li><b>Double-click</b> (does not collapse or expand the branch; use the arrow for that): analysis nodes
(tests, TCT, microstates) show their results, data nodes the data viewer.</li>
<li><b>Right-click</b>: view the data (for test nodes: the input of the test, i.e. the residual of the
previous test, the residual after the test, or the removed effect model), plot the accumulated
explained variance (Type II and III), rename the node, show all information about the node, delete it
(with all nodes below).</li>
</ul>
<h2>Data viewer</h2>
<p>As Ragu's data viewer: select one or several cells (subject &times; condition) of the table; the
mean of the selection is shown as a butterfly plot with its GFP (red). Click on the curves to show the
map at that latency; + / &minus; change the scale.</p>
<h2>Arrangement of the cell maps</h2>
<p>In TANOVA results, the maps of the cells of an effect form a grid: between subject factors vary
across rows, within subject factors (and the + / &minus; ends of continuous predictors) across columns.
With factors of one kind only, the first factor varies across rows. <i>Swap rows / columns</i>
transposes the grid. GFP results show the same arrangement as grouped bars.</p>
<h2>Figure toolbar</h2>
<table>
<tr><td><b>Home</b></td><td>Back to the original view of the figure.</td></tr>
<tr><td><b>Back / Forward</b> (arrows)</td><td>Step back and forward through the zoom and pan states
you have visited, like the back / forward buttons of a web browser. They have an effect only after
zooming or panning.</td></tr>
<tr><td><b>Pan</b> (cross)</td><td>Drag to move the plot, right-drag to scale it.</td></tr>
<tr><td><b>Zoom</b> (magnifier)</td><td>Drag a rectangle to zoom in.</td></tr>
<tr><td><b>Subplots / Axes</b></td><td>Adjust margins and axis properties.</td></tr>
<tr><td><b>Save</b></td><td>Save the figure as an image or PDF.</td></tr>
</table>
<p>While pan or zoom is active, clicks do not select latencies; click the button again to switch it
off.</p>
<h2>Maps</h2>
<p>Maps are seen from above, nose up, left is left; interpolation by biharmonic splines (as Matlab's
'v4'), red positive and blue negative. Every figure has a toolbar to zoom, pan and save it as an image
or PDF.</p>
"""),
("Scripting", """
<h1>Scripting</h1>
<p>Everything done in the GUI is recorded as a call of the <code>ragu2.Project</code> class in the
<i>Python calls</i> window. <i>Save script...</i> writes a complete script that repeats the analysis;
it gives identical results because the stored seeds and permutations are re-created. Example:</p>
<pre>
from math import nan
from ragu2 import Project

prj = Project()
prj.import_data(directory='/data/oddball', mask='*_std.txt', conditions=['std', 'dev'])
prj.set_data_properties('N1', sampling_interval=2.0, onset=-100.0, unit='ms')
prj.set_montage('N1', '/data/oddball/montage.xyz', axis_order='LR-AP-SI', flip=[False, False, False])
prj.filter_data('N1', low_cut=1.0, high_cut=30.0, order=4, notch=None)
prj.set_within_design('N1', [{'name': 'Stimulus', 'type': 'categorical', 'values': [1.0, 2.0]}], seed=123)
prj.set_between_design('N1', [{'name': 'Group', 'type': 'categorical',
                               'values': [1.0]*10 + [2.0]*10}], seed=456)
prj.set_options(n_runs=5000, normalize=True, threshold=0.05)
prj.run_tct('N2', between=['Group'], within=None, seed=7)   # None: every condition separately
prj.run_tests('N2', [['Stimulus'], ['Group'], ['Stimulus', 'Group']], domain='topographic')
prj.compute_overall_stats('N2')
prj.save('/data/oddball/results.mat')
</pre>
<p>Nodes are addressed by their ids (N1, N2, ...; see <i>Info</i>). Results are in
<code>prj.node(id).results</code>, data in <code>prj.node(id).data</code> and residuals in
<code>prj.residual(id)</code>. Data held in arrays can be added with
<code>prj.import_array(data, subjects, conditions, delta_x, onset)</code>.</p>
<p>Start the GUI with <code>python -m ragu2</code> (optionally followed by a project file).</p>
"""),
("Contrasts (t-maps)", """
<h1>Contrasts (t-maps)</h1>
<p><i>Analysis and Results &rarr; Contrasts (t-maps)</i> opens a display for user-defined contrasts, as
the t-mapper of Ragu. It works on the data of the selected node (for a topographic test node, on the
residual after the test).</p>
<ul>
<li><b>Groups defined by</b>: a categorical between factor whose levels can be chosen on each side, or
all subjects.</li>
<li><b>Positive / negative side</b>: the groups and the conditions averaged on each side; optionally,
baseline conditions are subtracted (e.g. (B &minus; A) of group 1 versus (B &minus; A) of group 2).</li>
<li><b>Window</b>: the data are averaged over this latency window. With <i>Follow the selection of
linked displays</i>, the window follows the time point / interval selected in any other display and the
contrast is recomputed.</li>
<li><b>Normalize</b>: maps are scaled to GFP = 1 before averaging.</li>
</ul>
<p>If both sides contain the same subjects, the contrast is <b>paired</b>: t-values are computed on the
within-subject differences and the TANOVA randomly flips the sign of each subject's difference map.
Otherwise the contrast is <b>unpaired</b> (two-sample t-test with pooled variance; the TANOVA shuffles
subjects between the sides). Sides that share only some subjects are not allowed. The display shows the
mean maps of both sides and their difference, the t-maps of both sides against zero and the t-map of the
contrast (constant colour scale, set with <i>t-map colour scale</i> and shared by all t-maps of all
displays; contour lines at every integer t, thick line at t = 0), the channels with maximal and minimal t, and the p-value of the TANOVA (global dissimilarity of
the two mean maps). <i>Export table</i> writes all values per channel to a CSV file. Pressing
<i>Compute</i> records the call in the Python calls.</p>
"""),
("Microstate analysis", """
<h1>Microstate analysis</h1>
<p>The microstate items are part of the <i>Analysis and Results</i> menu. Results are shown by
double-clicking a microstate maps or statistics node.</p>
<p>As in Ragu, ERP microstates are identified in grand means and their features are compared by
randomization tests (Koenig et al., 2014, Brain Topography 27:72-83).</p>
<h2>Identify microstate maps</h2>
<ul>
<li><b>Factor combination</b>: the grand-mean ERPs of its cells are clustered (e.g. W1, W1 &times; B1;
or all data). Continuous factors contribute the mean &plusmn; the regression for one standard deviation.</li>
<li><b>Range of k</b>: maps are computed for every k in the range. k-means (with restarts) or AAHC,
both polarity sensitive.</li>
<li><b>Time window</b>: only the time frames of this window enter the clustering (and the
cross-validation); it defaults to the analysis window of the Options and is stored with the maps. Maps are ordered by their mean
temporal centre of gravity.</li>
<li><b>Smoothing</b>: the labels can be smoothed in time (Ragu's method): the window size in ms is the
total width of the window in which the labels of neighbouring time points are counted; the Besag factor
is the penalty for non-smooth label sequences (larger = smoother).</li>
<li><b>Cross-validation</b> (as in Ragu): in every run, the subjects are split at random into a
learning set and a test set (each containing all groups of the categorical between factors used).
Maps are computed from the learning set, the labels obtained in the learning set are applied to the test
set, and the fit (mean spatial correlation between data and assigned maps) is plotted against k for
both sets. Choose the k where the fit of the test set reaches its plateau.</li>
</ul>
<p>The maps are stored in a new <b>microstate maps node</b> below the data node that was analysed (one
node per identification or loaded file). After the computation, you choose the number of maps to use;
all map sets are kept and the number can be changed in the display of the maps node. The cross-validation
plot uses the same y-axis for the learning and the test set.</p>
<h2>Load / save microstate maps</h2>
<p>Maps are saved as a CSV text file that is human readable and holds the maps of all k, one block per k
(<code># k = 4</code>, a header line <code>Class,Fp1,Fp2,...</code> with the channel labels, then one line
per map). When maps are loaded, their channel labels are checked against the montage of the data; maps
whose channels come in another order are reordered. Plain ASCII files of Ragu (one map per row, no labels)
can be loaded as well; then only the number of channels can be checked.</p>
<h2>Microstate statistics</h2>
<p>Select a microstate maps node. The effects are selected in the same dialog as the topographic and GFP
tests (see <i>Topographic tests</i>), including the <b>filter</b> on factors that are not modelled. Every
selected effect creates its own <b>microstate statistics node</b>. As for the tests, an information node
<i>Microstate statistics</i> is placed below the maps node, and the statistics nodes form a cascade below
it in the order of the effects (all effects are tested on the same data; the cascade only records the
order). The dialog also sets the number of maps, the analysis window (default: the window of the Options)
and the label smoothing. Statistics nodes of earlier versions that held several effects are converted
into this structure when the project is loaded.</p>
<p>For every effect (main effect or interaction, within and/or between factors) the maps are fitted
to the grand means of the cells of the effect (smoothing as set) and six features are computed for every
class: onset, offset, duration, area under the curve, centre of gravity and mean GFP. The effect size of a
feature is its variance across cells after removing all lower-order effects. Ragu2 obtains the
pure effect by projection onto the effect's subspace of the cell design. (The Matlab Ragu subtracted the
collapsed lower-order cell means directly; for three-way interactions this leaves main-effect variance in
the effect, so results for designs with three or more factors in one effect differ.) The null distribution
uses the stored permutations of the factors of the effect, as the TANOVA. Features that are undefined in a
cell (class absent) give no value; p-values are computed over the runs where the feature is defined.</p>
<p><b>Continuous (rank-scaled) between factors</b> are tested with the leave-one-out approach of Ragu:
features are computed for the grand means without each subject; the jackknife pseudo-values
n&middot;F(all) &minus; (n&minus;1)&middot;F(without subject) are related to the predictor (slope
&Sigma;X&middot;z / &Sigma;X&sup2;), and the predictor is permuted. This is slow when within factors are
part of the effect, because every run refits all leave-one-out grand means; reduce the number of runs for
a first look. Continuous within factors and combinations of continuous and categorical between factors
are not supported.</p>
<h2>Display</h2>
<p>Double-click a maps or statistics node. The display shows the maps and, for every cell, the GFP explained by
the model as coloured areas (the GFP of the assigned map scaled by its fit to the data, one bar per time
frame in the colour of the class; nothing outside the analysis window) and the GFP of the full data as a
black line; the gap between the two is the part of the GFP that the model does not explain. When the
effect contains between factors, the groups are shown in separate columns and the conditions (within
factors) in separate rows. The display also shows the
mean spatial correlation between the data and the assigned maps, and, for a statistics run, the p-values
of all classes and features (green: below threshold; AUC = area under the curve, COG = centre of
gravity; the full names are shown as tooltips of the column headers). Click a p-value to see that feature of that class in every cell of the effect as a bar graph. The bar
colour codes the levels of the first between factor of the effect, or, without between factors, of its
first within factor; the bars are grouped on the x-axis by the combinations of the levels of the other
factors (e.g. W1 \u00d7 W2 \u00d7 B1: colour B1, x-axis W1 \u00d7 W2; W1 \u00d7 W2: colour W1, x-axis W2).
The time cursor is linked to the other displays.</p>
"""),
("How to cite", """
<h1>How to cite</h1>
<p>Please cite the papers that describe the methods you used:</p>
""" + references_html() + """
"""),
("References", """
<h1>References</h1>
<ul>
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
        self.resize(980, 700)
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
        self.list = QtWidgets.QListWidget()
        for t, _ in TOPICS:
            self.list.addItem(t)
        ll.addWidget(self.list)
        split.addWidget(left)
        self.browser = QtWidgets.QTextBrowser()
        from .icons import KIND_LABEL, node_icon
        for kind in KIND_LABEL:
            self.browser.document().addResource(QtGui.QTextDocument.ImageResource,
                                                QtCore.QUrl(f"icon:{kind}"),
                                                node_icon(kind).pixmap(22, 22).toImage())
        self.browser.setOpenExternalLinks(True)
        split.addWidget(self.browser)
        split.setSizes([230, 750])
        self.list.currentRowChanged.connect(self._show)
        idx = next((i for i, (t, _) in enumerate(TOPICS) if t == topic), 0)
        self.list.setCurrentRow(idx)

    def _show(self, i):
        if 0 <= i < len(TOPICS):
            self.browser.setHtml(CSS + TOPICS[i][1])
            q = self.search.text().strip()
            if q:
                self.browser.find(q)

    def _filter(self, text):
        q = text.strip().lower()
        for i, (t, body) in enumerate(TOPICS):
            self.list.item(i).setHidden(bool(q) and q not in (t + body).lower())
