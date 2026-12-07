# figure_style - one consistent figure style

Gives every geotoolkit figure the same look: fonts, sizes, colour palette, grid, axis labels with units, map
furniture and publication-resolution saving. All other modules draw their charts with it. Status: **stable**.

## What it does

| Function | Purpose |
|---|---|
| `style_params(context)` | `rcParams` for `"paper"` (8 pt type, journal widths) or `"presentation"` (14 pt type) |
| `apply_style(context)` | apply the style globally |
| `style_context(context)` | apply the style inside a `with` block only |
| `PALETTE`, `STATUS_COLOURS`, `WIDTHS` | colour-blind-safe palette, pass / warning / fail colours, figure widths (inches) |
| `axis_label(quantity, unit)` | `"Au (g/t)"`; units default from `UNITS` |
| `set_axis_labels(ax, x, y)` | set both labels from names or `(quantity, unit)` pairs; returns the text artists |
| `label_map_axes(ax)` | Easting / Northing labels and equal aspect for plan maps |
| `add_north_arrow(ax)` | north arrow with label, in axes-fraction position; returns the arrow and label |
| `add_scale_bar(ax, length=None)` | scale bar in projected units; picks a round length and switches to km at 1000 m |
| `save_figure(fig, path, dpi=300, formats=None)` | save at publication DPI in one or several formats; creates folders |

## Quick start

```python
from matplotlib.figure import Figure
from geotoolkit.figure_style import (add_north_arrow, add_scale_bar, label_map_axes, save_figure,
                                     style_context)

with style_context("paper"):
    fig = Figure()
    ax = fig.add_subplot()
    ax.scatter(collar.x, collar.y, s=10)
    label_map_axes(ax)
    add_north_arrow(ax)
    add_scale_bar(ax)
save_figure(fig, "figures/collar_map.png", formats=("png", "pdf"))
```

## Use it in your own figures

* Call `apply_style()` once at the top of a script or notebook, or wrap single figures in `style_context()`.
* Use `axis_label()` for every axis so units are written the same way everywhere; extend units per call
  (`axis_label("Ag", "ppm")`).
* Use `STATUS_COLOURS` for pass / warning / fail displays so QA/QC and validation charts read the same.

## Limits

* The north arrow assumes grid north is up (projected or local grids). It does not compute grid convergence for
  geographic coordinates.
* The scale bar is correct only when the axes use metre (or other linear) coordinates and equal aspect.
* Fonts fall back to DejaVu Sans when Arial / Helvetica are not installed, so text width can differ slightly
  between machines.
