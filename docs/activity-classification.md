# Deterministic activity classification: Stage 1 scientific audit

Status: approved for the neutral pilot; 2026-12-05. Questionnaire UX, adult heuristic, growth-branch mapping and observation-reuse policy were accepted by the owner after the scientific recheck. This is a future implementation specification, not an empirically validated or deployed classifier. The old chat classifier has been removed; see the current methodology for implemented behavior.

## Source review and provenance

1. National Academies of Sciences, Engineering, and Medicine (2023), *Dietary Reference Intakes for Energy*, doi: [10.17226/26818](https://doi.org/10.17226/26818). [Chapter 5, Table 5-4](https://www.nationalacademies.org/read/26818/chapter/7) defines age-specific PAL categories used for the equations; Tables 5-15 and 5-16 specify the EER equations. PAL is total energy expenditure divided by basal metabolic rate, not an exercise-intensity score. The equations take a category, not a continuous PAL multiplier. The adult boundaries are 1.53, 1.68 and 1.85; ages 14–18.99 use 1.56, 1.73 and 1.92. All lower bounds inclusive, upper bounds exclusive; 1.00–<2.50 is the published classification domain. Some Chapter 7 population-estimate footnotes instead give 1.69 for adults or 1.57/1.74/1.94 for 14–18; use the primary equation-development Table 5-4 rather than those inconsistent footnotes. Existing EER coefficients are unchanged.
2. The same report, [Chapter 7, Table 7-1 and pp. 147–149](https://www.nationalacademies.org/read/26818/chapter/9), gives illustrative adult values approximately 1.4, 1.6, 1.75, 2.05. Its least-active routine includes ordinary walking and household activity. Its higher examples primarily describe seated occupations with additional exercise: the 1.6 example adds roughly 60–80 min brisk walking/day. They are not reference measurements of four non-training occupations. The accompanying discussion summarizes Black et al. (1996), a compilation of 574 DLW measurements across ages 2–95: sedentary routine about 1.4; some discretion to move 1.6–1.7; standing with substantial movement 1.8–1.9; demanding work or leisure 2.0–2.4. The report cautions that older occupational categories may no longer fit contemporary jobs and simple activity/step measures do not reliably recover individual PAL. Do not equate any particular job title or health-guideline exercise target with a fixed PAL.
3. FAO/WHO/UNU (2004), *Human energy requirements*, FAO Food and Nutrition Technical Report Series 1, [Chapter 5, sections 5.1 and 5.3.2 and Table 5.1](https://www.fao.org/4/Y5686e/y5686e07.htm). The factorial framework combines activity time and physical activity ratio over a 24-hour budget. Section 5.3.2 illustrates that an additional hour of moderate-to-vigorous daily exercise can raise PAL from 1.55 to 1.75. This is a population/lifestyle example, not a universal exercise dose-response coefficient. Table 5.1's standing-work example already includes aerobic exercise; it cannot be used unmodified as an occupation-only baseline. As an illustrative recalculation, replacing its exercise hour (PAR 4.2) with light leisure (PAR 1.4) reduces its daily time-weighted sum from 42.2 to 39.4, or PAL 1.64 rather than 1.76. This does not establish a new universal occupational anchor; it illustrates uncertainty in the on-feet choice. The FAO category boundaries differ from the DRI categories and are not used in Nutrium. The proposed increment assumes exercise displaces lower-cost activities; no exercise energy is added after selecting EER.

## Exact adult pilot rule

The approved Russian questions and choice copy live in [the UX specification](miniapp-ux.md#approved-training-and-non-training-activity-screens). The initial classification must not require model calls. Represent answers as explicit categorical values, not fictitious exact measurements. The table below defines the proposed stable semantic identifiers and anchors (names are descriptive, not mandated storage schema).

| Non-training answer | Identifier | PAL proxy anchor | Rationale and limitation |
|---|---|---:|---|
| Mostly seated, short trips and chores | seated_short | 1.40 | DRI inactive reference and Black's sedentary example; daily living already included. May underestimate more mobile seated people. |
| Mostly seated, about an hour or more moving actively | seated_mobile | 1.60 | DRI low-active illustrative reference and lower Black range; not a precise one-hour cutoff. |
| Most of day on feet with frequent movement | on_feet | 1.75 | DRI active reference; slightly below Black's 1.8–1.9 range for substantial standing/movement. Deliberately modest engineering anchor because jobs differ. |
| Several hours of demanding physical work | demanding_work | 2.05 | DRI very-active reference, near lower end of Black's 2.0–2.4 strenuous range. Occupation alone is not a measurement. |

| Training duration answer | Interval, hours/week | Representative h |
|---|---|---:|
| No training | exactly 0 | 0 |
| Less than 2 hours | 0 < h < 2 | 1 |
| 2–5 hours | 2 <= h < 5 | 3.5 |
| 5–10 hours | 5 <= h <= 10 | 7.5 |
| More than 10 hours | h > 10 | 12 |

Finite-bin midpoints are engineering estimates. The 12 h open-bin representative is a pragmatic assumption, not a measured average or upper limit. At exactly 5 hours select the 5–10 bin. A non-training answer skips duration, clears contradictory legacy flags, and records explicit absence; a training answer must supply one valid nonzero duration category. No assumed defaults or steps. Preserve the actual answer interval and training classification separately from the computed estimate. Do not fill legacy session count, duration, intensity or steps with invented values.

Proposed proxy: `PAL_proxy = everyday_anchor + 0.20 * representative_hours_per_week / 7`. This linearization of the FAO illustrative increment is a Nutrium assumption; it assumes moderate-to-vigorous average training rather than distinguishing exertion and rest time. It is not a measurement or individualized PAL. It selects a DRI equation category only. Calculate without premature rounding; use exact fixed-point/rational comparisons or equivalent tested integer comparisons so e.g. 1.75 + 0.20 * 3.5 / 7 = 1.85 classifies as very active. The nominal table:

| Everyday anchor | No training | <2 h | 2–<5 h | 5–10 h | >10 h |
|---|---|---|---|---|---|
| 1.40 | 1.4000 I | 1.4286 I | 1.5000 I | 1.6143 L | 1.7429 A |
| 1.60 | 1.6000 L | 1.6286 L | 1.7000 A | 1.8143 A | 1.9429 V |
| 1.75 | 1.7500 A | 1.7786 A | 1.8500 V | 1.9643 V | 2.0929 V |
| 2.05 | 2.0500 V | 2.0786 V | 2.1500 V | 2.2643 V | 2.3929 V |

I = inactive, L = low active, A = active, V = very active. These labels describe modeled total expenditure, not fitness, exercise habits or health. Every cell is within the adult DRI range; uncertainty scenarios may exceed it, so they cannot be interpreted as measured PAL. The highest category saturates; no extrapolated EER equation. Do not add exercise calories or multiply BMR by this proxy to produce the goal. The type of training selects the existing adult protein branch independently (none / non-resistance / resistance); use the approved goal, reference mass, constraints and pins in [methodology](methodology.md).

## Sensitivity check performed 2026-12-05

Executed read-only Python in the repository dependency environment, using exact fractions for the classification grid and actual `domain.eer` for illustrative EER differences. For each of 20 possible combinations, vary one assumption at a time; lower/upper interval endpoints are limits, not new answer definitions (16 h is only a stress case for the open interval). I/L/A/V strings are rows in the order above. These scenarios are deliberately selected perturbations, not estimated confidence bounds, observed distributions or a probability of error.

| Stress case | Categories by row | Cells changed vs nominal |
|---|---|---:|
| Nominal | IIILA / LLAAV / AAVVV / VVVVV | 0/20 |
| Training increment 0.10 instead of 0.20 | IIIIL / LLLAA / AAAVV / VVVVV | 5/20 |
| Training increment 0.30 | IILAV / LLAVV / AAVVV / VVVVV | 4/20 |
| Everyday anchors minus 0.05 | IIILA / LLLAV / AAAVV / VVVVV | 2/20 |
| Everyday anchors plus 0.05 | IILLA / LLAVV / AAVVV / VVVVV | 2/20 |
| Training hours 0, 0, 2, 5, 10 (lower limits) | IIILA / LLLAV / AAAVV / VVVVV | 2/20 |
| Training hours 0, 2, 5, 10, 16 (upper stress) | IILAV / LLAVV / AAVVV / VVVVV | 4/20 |
| Increment 0.10 and anchors minus 0.05 | IIIII / LLLLA / AAAAV / VVVVV | 7/20 |
| Increment 0.30 and anchors plus 0.05 | IILAV / LAAVV / AAVVV / VVVVV | 5/20 |

The classifications are monotonic in both inputs on the nominal grid, all four categories are reachable, and no training category is raised by selecting strength rather than non-strength. The grid is sensitive near boundaries. In particular seated with 2–5 h/week can be I or L depending on workload; seated with extended movement and 2–5 h/week can be L or A; on-feet with 2–5 h/week is exactly at the A/V boundary in the nominal model. High-volume seated athletes are especially uncertain. The measured outcome of the stress exercise is instability of some classifications, not evidence that a different coefficient is more accurate.

An additional full-factorial check combined all three anchor shifts (−0.05, 0, +0.05) with all three increments (0.10, 0.20, 0.30), holding representative hours fixed: nine perturbations per cell. The reachable category sets were:

| Everyday anchor | No training | <2 h | 2–<5 h | 5–10 h | >10 h |
|---|---|---|---|---|---|
| 1.40 | I | I | I/L | I/L/A | I/L/A/V |
| 1.60 | L | L/A | L/A | L/A/V | A/V |
| 1.75 | A | A | A/V | A/V | V |
| 2.05 | V | V | V | V | V |

11 of 20 cells were invariant and 9 could change. This is not a user error rate. Separately, comparing the nominal-slope lower and upper duration stress grids shows six changing cells out of 16 trained cells. The most sensitive nominal-duration cell (seated routine, >10 h) spans all four equations under the factorial stress assumptions, a starting EER difference of 808.37 kcal/day for the first synthetic adult below. Neither the perturbations nor the open-bin representative define plausible statistical bounds for any individual. The short form deliberately trades precision for usability; present the result as approximate and allow review of the profile inputs.

Actual EER calculations in kcal/day, independent of goal offset or macro rounding:

| Synthetic profile | I | L | A | V |
|---|---:|---:|---:|---:|
| Male, 20, 187 cm, 75 kg | 2809.47 | 3037.47 | 3200.71 | 3617.84 |
| Female, 35, 165 cm, 65 kg | 2044.50 | 2208.52 | 2346.10 | 2579.43 |
| Male, 18, 180 cm, 70 kg | 2901.03 | 3076.56 | 3409.05 | 3810.39 |
| Female, 18, 165 cm, 60 kg | 2090.24 | 2312.81 | 2467.45 | 2771.21 |

For the first adult profile a one-category move changes EER by 163–417 kcal/day; for the second by 138–233. These are illustrative differences, not personal error estimates. Adjacent published regressions can cross for unusual anthropometry, so monotonic category assignment does not guarantee monotonic EER everywhere. No independent measured PAL dataset matching these exact questions was evaluated. Existing DRI fit/validation does not establish accuracy of this new questionnaire. The previously documented adaptive estimator has separate validation and only operates when diary evidence qualifies. It cannot guarantee correction of an incorrect initial target or systematic logging bias.

### Reproduction of the nominal and stress grid

```python
from fractions import Fraction as F
from itertools import product

anchors = list(map(F, ["1.40", "1.60", "1.75", "2.05"]))
hours = list(map(F, ["0", "1", "3.5", "7.5", "12"]))
cuts = list(map(F, ["1.53", "1.68", "1.85"]))

def grid(k=F(".20"), delta=F(0), h=hours):
    return [
        "ILAV"[sum(a + delta + k * t / 7 >= cut for cut in cuts)]
        for a, t in product(anchors, h)
    ]

nominal = grid()
for result in (
    grid(F(".10")), grid(F(".30")),
    grid(delta=F("-.05")), grid(delta=F(".05")),
    grid(h=list(map(F, ["0", "0", "2", "5", "10"]))),
    grid(h=list(map(F, ["0", "2", "5", "10", "16"]))),
    grid(F(".10"), F("-.05")), grid(F(".30"), F(".05")),
):
    print(sum(a != b for a, b in zip(nominal, result)),
          ["".join(result[i:i+5]) for i in range(0, 20, 5)])

variants = [grid(k, delta) for k, delta in product(
    map(F, [".10", ".20", ".30"]), map(F, ["-.05", "0", ".05"])
)]
reachable = ["".join(c for c in "ILAV" if c in s)
             for s in map(set, zip(*variants))]
assert sum(len(s) == 1 for s in reachable) == 11
print(reachable)
```

## Recommendation and implementation gates

The owner approved retaining the nominal adult mapping as an explicitly approximate initial pilot rule rather than optimizing unsupported coefficients against synthetic cases or reintroducing a detailed questionnaire/LLM. Assess user comprehension and agreement with independent activity histories during pilot testing, with consent and minimum personal data. Do not present agreement with another subjective estimate as validation against DLW. Clinical/real-world precision is not established.

For eligible growth profiles the owner accepted the same nominal anchors and training increment with the published Table 5-4 youth thresholds (1.56, 1.73, 1.92). The adult baseline anchors and exercise increment are not validated for growing adolescents; their reuse is an explicit pilot approximation. Applying the youth thresholds changes the 1.60/2–5 h cell to L and 1.75/2–5 h cell to A; all other nominal cells remain the same. The approved future product requires full functionality from 14 with age-appropriate mechanisms. Existing runtime age/risk gates remain protective pending the separate numerical and real-user release gates in Blocks 4 and 10; they are not the approved future UX or permanent feature scope. Recompute the category from the structured answers on transition to the adult branch at 19 and explicitly review the target; never silently substitute adult thresholds for the growth branch. The questionnaire collects an actual birth date so age can be derived automatically.

The approved observation-reuse policy is in [the UX specification](miniapp-ux.md#approved-deterministic-pilot-classifier). Restart on changed everyday routine, training presence/type or duration band even when the inferred category is unchanged, and retain existing safeguards for corrections to birth date/age, sex, height and eligibility. Preserve qualifying evidence for unchanged estimation inputs, goal/pace/goal weight, routine diary weights, clock changes and representation-only metadata changes. Preserve diary facts and invalidate affected pending estimates/proposals. These are conservative engineering rules, not validated indicators of expenditure change.

Stage 2 requires versioned classification provenance, consistency with the existing EER/protein policy, explicit storage of training presence and resistance without fabricating counts, reconciliation of stale flags and the approved observation-reset semantics. Verify every combination for both age branches and all exact boundary cases, skip logic, unsupported profiles, no model calls, edits and unchanged legacy profiles, and rejection of missing or contradictory answers. Current scientific documentation and the expanded About copy must describe the deployed version, not a prospective classifier. No runtime, test, migration or dependency modifications are authorized during Stage 1.
