# Login illustration

- Approved visual: `docs/evidence/design/login-approved-reference.png` at repository root (user-selected original, 1487 × 1058)
- Production asset: `web-workbench/assets/login-dawn-background.png` (1486 × 1058, 2,281,101 bytes)
- Created with the built-in image generation/edit tool, not a CLI or a DeepSeek call
- Edit scope: remove rasterized form controls and footer text; retain the supplied sea, bridge, crowd, walking person, dawn sky, and left-side mist composition
- The form, icons, links, dialogs, and text are live HTML, not a screenshot overlay
- UI icon paths use the existing Lucide/Feather icon family; see `../licenses/lucide.txt`

## Final asset-edit prompt

Use case: precise-object-edit. Asset type: background illustration for the EXISTING login webpage. The supplied image is the approved finished page composition, not a loose inspiration. Make exactly one narrowly scoped edit: remove ALL UI text and controls from the left cream-colored blank region (Chinese heading and subtitle, account/password labels, outlined fields and field icons, remember-me checkbox, forgotten-password text, teal login button), and remove the tiny footer links at the very bottom left. Inpaint these removed UI areas with the SAME continuous pale cream paper/oil-paint texture already surrounding them. Leave this left area empty so actual HTML form controls can be overlaid by the developer. CRITICAL INVARIANTS: keep the exact image dimensions and framing (1487 x 1058 landscape), do not crop, do not recompose; leave EVERY illustration element unchanged, including the rich blue sea and its black/white wave marks, pale blue mist fade at left, black linework on the bridge, all monochrome people clustered at bottom left in their exact existing positions and poses, the colored teal-jacket walking person at upper right, their shadows, peach-colored dawn sky/clouds and rising sun. Preserve the same texture, colors, horizon, bridge perspective, relative sizes, and existing artwork pixel-for-pixel wherever not inside removed UI. No new people, no new objects, no style change. Output only the cleaned background image, no text of any kind, no UI, no logo, no watermark.

The tool returned an image one pixel narrower than requested. The implementation preserves its aspect ratio; it does not stretch people or bridge geometry. Fine raster brush texture is not claimed to be pixel-identical to the original after the inpainting pass.
