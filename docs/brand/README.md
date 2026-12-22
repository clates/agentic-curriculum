# OtterOtter brand

The mark is two otters curled as a yin-yang, nose to nose at the centre, each tail sweeping round
the outside: one slate, one sand. It was traced from artwork Chris chose on 21 December 2026 and
recoloured to the site's slate. It sits on a white disc, because the sand otter is too close to the
cream page (1.16:1) to show without one.

| File                    | Use                                                                                                       |
| ----------------------- | --------------------------------------------------------------------------------------------------------- |
| `otterotter-mark.svg`   | The mark at 64 pixels and up: social images, the apple touch icon, print                                  |
| `otterotter-lockup.svg` | Mark and name together, for anything outside the app. The name is Recursive SemiBold turned into outlines |
| `palette-samples.html`  | The palette with three accent options on real pieces of the screens, with contrast ratios                 |

In the app the mark comes from `frontend/components/ui/BrandName.tsx`, next to the name as text, so
the name still follows `copy.app.name`.

## Colours

| Role                        | Colour                                           | Token                |
| --------------------------- | ------------------------------------------------ | -------------------- |
| Page                        | cream `#f6f1e6`                                  | `--background`       |
| Boxes on the page           | paper white `#fffcf6`                            | `--color-white`      |
| Ink                         | slate `#1f2933`                                  | `--foreground`       |
| Buttons, links, the mark    | slate `#405266` (600), `#263444` (800, the mark) | `primary-*`          |
| The light otter in the mark | sand `#ebe0cb`                                   | mark only            |
| Muted text and rules        | slate greys from cream to ink                    | `neutral-*`          |
| Current step                | reed ochre `#c49a2c`                             | `secondary-*`        |
| Keyboard focus ring         | river blue `#275d8e`                             | `accent-*`           |
| Done / needs a fix          | green / red, unchanged                           | `sage-*`, `danger-*` |

To try option B or C from the sample page, replace the `secondary-*` and `accent-*` scales in
`frontend/app/globals.css` with that option's values (listed under each option's swatches as the
500 and 600 steps; the full scales are in the hand-off's `palette/` folder).
