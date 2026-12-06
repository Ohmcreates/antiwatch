# Satellite Verification Limitations

Project Watch uses Sentinel-2 (`COPERNICUS/S2_SR_HARMONIZED`) with a Sentinel-1 (`COPERNICUS/S1_GRD`) SAR fallback for road construction verification. Auditors must interpret `satellite_results` and `payment_without_visible_change` flags with the following physical and remote-sensing constraints in mind:

1. **10 m Spatial Resolution:** Sentinel-2 RGB/NIR bands have a 10 m pixel size (and SWIR B11 is 20 m). Small structural works (culverts, drains, retaining walls) cannot be resolved reliably.
2. **Narrow Rural Roads:** PMGSY rural roads typically have a 3.75 m carriageway (6–7.5 m formation width), which is narrower than a single 10 m Sentinel-2 pixel. Mixed-pixel effects with adjacent vegetation or soil reduce signal-to-noise ratio, which is why we subtract a 150–250 m control ring.
3. **Resurfacing Not Detectable:** Periodic maintenance, thin bituminous overlays, or resurfacing over an existing paved road rarely produce a strong NDVI drop (`>= 0.15`) or brightness rise (`>= 0.05`). A `no_change` result on a resurfacing/upgradation contract is not proof of non-execution.
4. **Monsoon Cloud Cover:** From June to September across North India, persistent cloud cover (`CLOUDY_PIXEL_PERCENTAGE >= 20%`) often leaves fewer than 3 clear Sentinel-2 scenes in a 60-day window. Sentinel-1 VV SAR provides a cloud-penetrating fallback, though SAR backscatter is sensitive to surface moisture and flooding.
5. **Lead, Not Proof:** Satellite flags are **risk leads for field audit** and must be corroborated with physical measurement books and site inspections.
