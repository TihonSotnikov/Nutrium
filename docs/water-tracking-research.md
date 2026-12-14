# Water intake tracking: scientific foundation

Historical research snapshot, 2026-12-09. The proposed independent beverage tracker is superseded by the owner's exploratory integrated food-and-drink idea in [TODO](../TODO.md). Neither approach is an approved current implementation specification. Reassess applicability of these sources and reference values before any future water-tracking work.

## 1. Scope and evidence method

Targeted narrative review of dietary reference standards, isotope-based studies, validation of intake records, intervention trials and clinical/sports guidance. Prefer original guidelines, primary studies and systematic reviews of randomized trials; distinguish reference intakes, observational associations, clinical outcomes and product choices. Searches included European, North American and Russian references, fluid diaries, water turnover prediction, beverage hydration, reminders, clinical restrictions and 2026 studies. This is not a registered systematic review, formal GRADE assessment or clinical validation of Nutrium. Some journal pages were inaccessible; where needed the published abstract or indexed results were used. No claim of exhaustive coverage.

## 2. What is measured

| Quantity | Definition and units | What it can establish |
| --- | --- | --- |
| Plain drinking water | Volume of ingested unflavored water, still or sparkling, mL | A specific drinking habit. Excludes water in other drinks and foods. |
| Beverage volume | Sum of consumed drink volumes, mL | Practical fluid diary. Beverage volume is not exactly its water content. |
| Water from beverages | Mass of actual water in all consumed drinks, g, approximately equivalent to mL of pure water | Part of dietary water. Requires composition if precise. |
| Total dietary (preformed) water | Water from plain water, all other beverages and food moisture, g or L water equivalent/day | Quantity addressed by EFSA and IOM reference intakes. Excludes metabolic water and other nondietary influxes. |
| Water turnover (WT) | Water exchanged by the body per unit time, L/day | Physiological flux, including nondietary sources; not required plain water or required beverage volume. |
| Hydration status | Body water balance and distribution, evaluated using appropriate physiological observations | Not inferable from a diary subtotal or achievement of an intake target. |

For a complete composition-based calculation, with consumed mass m_i in g and water fraction f_i (0–1 by mass), dietary water in g = sum(m_i × f_i). A known density rho_i (g/mL) converts consumed volume v_i to mass m_i = v_i × rho_i. Water per 100 g is divided by 100 for f_i. Water grams can be displayed approximately as mL pure water (density about 1 g/mL); this is not the volume of the original food/beverage. Unknown composition remains unknown, not zero. No calculation from the calorie/macronutrient vector by subtraction is justified: ash, fiber and other constituents, rounding, recipe and preparation differences matter. No automatic assumption of 1 mL = 1 g for non-water items.

Water balance also includes metabolic water and minor respiratory/skin inputs, and losses via urine, stool, sweat and respiration. Stable body water implies input approximately equals output over an appropriate interval; it does not mean all water turnover must be consumed as drinking water. [1,2,5,6]

Tea, coffee, milk and other drinks contribute water. Moderate coffee intake in habitual coffee drinkers did not impair hydration relative to water in a small crossover trial [9]. A short-duration beverage trial found comparable 4-hour urine output for several beverages, including tea and coffee, relative to water; milk and oral rehydration solution had lower urine output [8]. These findings do not establish permanent hydration multipliers. Alcoholic drinks contain water but are not a recommended hydration strategy; water content is distinct from net fluid balance and beverage health effects. Do not prescribe ORS or sports drinks routinely.

## 3. Published reference intakes

All EFSA and IOM table values below are total dietary water (L/day), including food. They are Adequate Intakes (AI), not minimum requirements, measured individual needs, treatment doses, or upper limits.

| Population | EFSA 2010 [1] | IOM 2005 / Health Canada [2,3] |
| --- | ---: | ---: |
| Girls 9–13 | 1.9 | 2.1 |
| Boys 9–13 | 2.1 | 2.4 |
| Females 14–18 | 2.0 | 2.3 |
| Males 14–18 | 2.5 | 3.3 |
| Adult females | 2.0 | 2.7 |
| Adult males | 2.5 | 3.7 |
| Pregnancy (adult) | 2.3 | 3.0 |
| Lactation (adult) | 2.7 | 3.8 |

EFSA used observed consumption and urine concentration / water-to-energy considerations under moderate temperature and activity (PAL 1.6); its adult values also apply to older adults. IOM used observed US median intakes with hydration evidence and acknowledged the inability to define a single requirement across environments and individuals. The AI is not an EAR or RDA. Habitual intake at or above AI supports adequacy under applicable conditions; below AI cannot establish individual inadequacy. A single day is even less informative. No percentage of dehydration, minimum safe volume, or health score follows from the AI.

The IOM estimated approximately 3.0 L/day and 2.2 L/day of beverages for US men and women aged 19–30 from survey data; beverages accounted for approximately 81% of total intake. These are survey-derived approximations, not extra plain water on top of drinks. ESPEN's geriatric guidance [11] uses a conditional 80% beverage contribution to derive 2.0 L/day for older men and 1.6 L/day for older women, unless clinical circumstances require otherwise. NHS [4] offers a practical 6–8 cups/glasses of fluids per day, counting tea, coffee and milk; amounts vary by cup size and circumstances.

Russian recommendations (MR 2.3.1.0253-21, section 4.3, tables 7–8) [10] describe 1.0–1.5 mL/kcal in normal adult conditions and a 1 mL/kcal reference in temperate inland climate and moderate activity. They describe a roughly 60% share from water, drinks and liquid dishes (including soups), with 40% from solid food. Table 7 gives the following water/drink ranges for ages 18–64 and BMI 20–25 kg/m² at optimal indoor microclimate:

| PAL | Male, L/day | Female, L/day |
| ---: | ---: | ---: |
| 1.4 | 1.3–1.4 | 1.0–1.1 |
| 1.6 | 1.5–1.6 | 1.2–1.3 |
| 1.9 | 1.8–1.9 | 1.4–1.5 |
| 2.2 | 2.1–2.2 | 1.7–1.8 |

This is relevant to the Russian-language audience but does not validate individualized prescriptions; the table cites a building microclimate standard, not an individual intake validation study. Its categorization of soups and reference population differ from other sources. Neither these PAL rows nor the US beverage shares should be directly mapped to Nutrium's DRI 2023 activity classes.

Illustration of the effect of an assumed food-water share: if beverage water is approximated as 0.8 × EFSA total water, the references are 1,600 and 2,000 mL/day (female/male). Assuming 0.6 instead gives 1,200 and 1,500 mL/day. These are sensitivity examples, not adopted targets. Food contribution varies with diet; a fixed share is a product approximation and the Russian liquid-dish definition differs. No such fraction identifies the share that must be plain water.

## 4. Personalization and its limits

Real requirements vary with body size/composition, activity, sweat, ambient conditions, dietary osmotic load, health, pregnancy/lactation and other factors. Nutrium's profile stores age, sex, height, weight, usual activity and coarse training categories, but no directly observed hydration status, daily sweat loss, diet water content or reliably measured PAL. See [activity-classification.md](activity-classification.md) for limitations of the existing proxy.

- Age/sex reference: valid as a population-level total-water AI within the source's population and conditions. An approximate beverage reference requires an explicit conversion assumption, except when the source already gives a drinks reference. No validated plain-water-only target follows from these standards.
- Body mass rule (e.g. 30 mL/kg/day): no general validated individual oral drinking prescription identified. NICE CG174's 25–30 mL/kg/day [12] is initial IV maintenance for hospital patients, subject to monitoring and adjustment, not a consumer drinking-water equation. Linear extrapolation to extreme body weights is particularly questionable.
- Energy rule: a conditional reference exists in Russian guidance [10] and water-per-energy considerations inform EFSA [1]. If explored, distinguish expenditure from an intentional dietary calorie target. A weight-loss calorie target should not mechanically reduce a hydration goal. A fixed coefficient does not identify sweat losses or dietary water, and is not an individual adequacy test.
- Yamada et al., Science 2022 [5]: isotope-tracked WT in 5,604 people across the lifespan, associated with age, sex/body composition, activity and environmental factors. Prediction equations include climate and lifestyle variables. The dependent variable is turnover, not a plain-water target, and even converting turnover to dietary water requires accounting for nondietary inputs. A 2026 validation in male collegiate sprinters [7] found overestimation of WT by about 500 mL/day. This illustrates transfer uncertainty, not a correction factor for other users.
- Watanabe et al., 2024 [6]: cross-sectional calibration of habitual WT and preformed water among 141 Japanese adults aged ≥65, using 71 for model development and 70 for validation. Preformed water prediction R² = 0.623 in development; validation Spearman r = 0.477. Uses questionnaire data including already reported beverage intake; external validity unestablished. It predicts observed consumption, not an optimized individual requirement.
- 2026 CALERIE secondary analysis [13]: 219 healthy adults without obesity, extensive baseline variables, isotope-derived habitual preformed water. Best ridge model with 25 predictors explained 38% of variance. Predicting habitual intake, even with rich data, is not a treatment target or validated adequacy threshold.

Conclusion: personalization can select a relevant population reference or help a user record a chosen goal. Evidence reviewed does not establish a sufficiently validated individual prescription from the current profile. No automatic hydration adaptation from daily weight, calorie target, logged volume or estimated energy expenditure. Acute body-mass changes are confounded by fluid, glycogen, food and other factors; a water diary cannot correct the existing energy estimator.

## 5. Is tracking useful?

A fluid-specific diary has measurement evidence. A 2017 validation study [14] compared seven-day fluid records with deuterium-based estimates in 96 adults: average difference −131 mL/day but SD of differences 845 mL/day, with repeated-record ICC 0.85 (95% CI 0.77–0.90). The study excluded several conditions and high exercise / intentional weight change; good group-level agreement or repeatability does not imply accurate individual daily estimates. Industry involvement is disclosed. A 2023 biomarker comparison [15] found underreporting of total water by 18–31% with automated 24-hour recalls and 43–44% with four-day food records. These are study-specific estimates, not correction factors for Nutrium. A separate quick water diary could reduce recording friction; effectiveness and adherence must be measured locally.

Clinical benefit of increasing intake is a separate question. A 2024 systematic review [16] found only 18 eligible randomized trials with varied populations, doses and endpoints. Some trials suggested weight-loss or kidney-stone benefits; evidence for other outcomes was sparse. A separate 2024 meta-analysis of eight trials in overweight/obese participants [17] found no significant pooled body-weight difference (−0.33 kg, 95% CI −1.75 to 1.08; I² 78%). Replacing caloric drinks with water can reduce energy intake, but generic water logging or increased water does not establish weight loss.

The 2026 PUSH trial [18] randomized 1,658 stone-forming participants with low urine volume to a multicomponent adherence intervention or guideline-based care. Urine volume increased modestly more in the intervention group, but symptomatic recurrence at roughly two years did not differ significantly (HR 0.96, 95% CI 0.77–1.20). More early urinary symptoms and some asymptomatic hyponatremia occurred in the intervention group. A December 2026 secondary analysis [19] associated higher achieved urine output with lower recurrence risk; achieved exposure is not randomized and cannot establish the effect of reminders. These results concern a specific clinical population, not healthy consumer users. The trial does not negate clinical indications for adequate fluid intake.

No evidence identified that Nutrium-style logging, streaks, mandatory targets or routine reminders improve clinical outcomes in generally healthy users. Logging is justified by user preference, factual self-observation and the opportunity to identify drinking habits; health benefit is not established by feature availability. Reminder usefulness, frequency and burden remain product hypotheses. Avoid claims of detoxification, universal weight loss, disease prevention or guaranteed hydration.

## 6. Applicability and safety

| Population / condition | Evidence and product implication for discussion |
| --- | --- |
| Generally healthy adults | Reference intakes apply within source conditions. Thirst and ordinary drinking opportunities regulate intake for many people; use a reference as context, not a compulsory quota. |
| Adolescents and younger children | Age-specific references exist; adult assumptions cannot be blindly extended. Clinical conditions, development and existing product age/eligibility policies matter. Infant feeding is outside this research's proposed consumer scope. |
| Older adults | Reduced thirst/access and other factors raise low-intake dehydration risk. ESPEN recommends offering drinks proactively, with clinical exceptions [11]. No blanket rule to rely on thirst alone. |
| Pregnancy and lactation | Separate AI values exist, but current profile intentionally does not collect which circumstance applies. Do not infer the category, automatically prescribe a target or override restricted mode. |
| Heart/kidney disease, impaired excretion, prescribed fluid restriction, relevant medications | Individual clinical fluid plans can differ materially. General targets and prompts should not contradict them. The generic circumstances field cannot determine an appropriate clinical plan. |
| Heat, strenuous exercise, fever, vomiting/diarrhea | Losses can change substantially; neither a routine activity category nor a fixed extra-volume rule captures them. Exercise-associated hyponatremia consensus favors drinking to thirst to avoid overdrinking in endurance settings [20]; specific performance, occupational heat and rehydration plans require separate methods. |
| Eating disorders / compulsive tracking | Preserve existing neutral/restricted policies. Numeric quotas and deficit prompts could undermine them; factual logging availability in such modes is an open product decision. Do not request diagnosis details for this feature. |

Rapid excessive fluid intake can cause dilutional hyponatremia, including in otherwise healthy people. IOM did not establish a chronic upper intake level; absence of a UL does not imply unlimited safety [2]. Renal excretion capacity is variable and can be reduced in exercise or illness. Do not translate a maximal excretion figure into a safe drinking rate or impose an invented universal clinical cap. Do not encourage catch-up drinking, reward overshooting targets, prescribe hourly minimums, or classify a user as dehydrated based on logs. An input sanity check is an engineering constraint, not a medical upper limit. If clinical restrictions or unusual losses apply, defer to clinical advice; log volume alone is not a diagnostic tool.

## 7. Implications of the current Nutrium model

Inspected AGENTS.md, methodology.md, product.md, miniapp-ux.md, round-five-acceptance.md, domain.py, storage.py, policy.py, mini_service.py and relevant FoodFields/recognition references. The current model:

- Nutrition and FlatFood carry kcal, protein, fat, carbs and portion/basis units (g, mL, serving), optional density/serving mass, but no water fraction or reliable beverage classification. A drink recorded in grams does not imply its water content; a volume entry need not be a drink. The existing volume conversion policy explicitly requires evidence for cross-unit conversion.
- ProfileData includes coarse habitual activity and a general circumstances response. It intentionally lacks condition-specific details. A restricted profile may lack fields needed even for an age/sex reference; eligibility for energy goals is not itself hydration-specific validation.
- Account settings are persisted separately from diary days and entries. Diary days have stable IDs, start instants and time-setting versions, and entries are owned and versioned. Diary output distinguishes food totals, existing target and neutral mode. Reuse those semantics in future design review; no storage or API shape is selected here.
- Historical food-day completeness, nutrition totals, meal periods, energy observation/adaptation, reports, export and deletion semantics must be preserved. A water-only entry is not evidence that a food diary day is complete or that zero calories were consumed.

If automatic counting is considered, distinguish beverage volume from water content; existing food entries alone cannot calculate total water. A future composition source such as USDA FoodData Central could supply water per mass for matched foods but would require coverage, recipe, unit, source and uncertainty validation. Avoid guessing from names or treating missing composition as zero. If an ordinary caloric beverage is represented in both food and fluid displays, count a single underlying consumption event in the relevant aggregates; edits, deletion, templates and retries must remain consistent. Do not make water tracking require an LLM call. These are constraints for later design, not an approved architecture.

## 8. Scientific decision boundary for Stage 2

| Candidate | Scientific assessment / unresolved decision |
| --- | --- |
| Optional manual plain-water logging | Directly supports requested habit tracking, simplest defensible metric; cannot be compared to total-water AI. |
| Optional manual beverage-volume logging | Better coverage of drinking habits; beverage selection and double-counting with food need design. Clarify whether soups count, how alcoholic drinks are treated, and distinguish volume from water content. |
| Composition-based total dietary water | Closest to dietary standards but needs validated composition and coverage. Adds data complexity and uncertain estimates. |
| No goal, user-selected goal, population reference | All remain open. No target is required for a useful diary. A user-selected goal is a preference, not a calculated medical need. A displayed reference must match the tracked metric, explain assumptions and avoid claims of deficiency. |
| Automated individualized target | Not supported for current inputs by the reviewed evidence. Do not adopt a fixed mL/kg, mL/kcal, PAL or turnover conversion without additional method development and validation. |
| Reminders and history | Descriptive history is compatible with factual tracking; reminders can support a habit but are not proven clinical benefit. No punitive or catch-up prompts. |
| Tracking in restricted/neutral mode | Separate decision with safeguards; do not silently restore numeric feedback already suppressed for other reasons. |

Proposed discussion order: select the metric and its relationship to existing beverage entries; decide whether any target or reference is wanted and who may see it; decide whether reminders, statistics and automatic accounting belong in the first version. Then specify and approve UX before implementation. No feature behavior, schema, copy or thresholds are committed by this research.

Future validation must distinguish arithmetic/API and migration tests, usability and self-report completeness, and empirical hydration/clinical validation. The first can verify sums, units, ownership, idempotency, edit/delete, historical dates and opt-in transitions; it cannot establish that a recorded amount equals actual ingestion or hydration. Missing logs must not be interpreted as measured zero intake. Preserve records on opt-out unless the owner explicitly approves different semantics; deletion/export integration and data-preserving deployment require separate review. No runtime tests were run for this documentation-only stage.

## 9. Revised scope following owner clarification (2026-12-09)

### Confirmed owner direction

- Independent, optional manual drinking tracker, disabled until explicitly enabled. Exclude water contained in food; do not extend nutrition recognition, food schemas, provider prompts, LLM calls or food composition calculations for this feature.
- Offer a separate yes/no screen after the existing onboarding questionnaire, alongside supplementary setup screens. No new profile questions. The preference is available in settings and can be switched on or off later.
- When enabled, show a compact additional diary tile, a drinking history chart with bars and a daily goal reference, and settings for manual goal adjustment.
- Exactly two existing user-facing modes, full and restricted. No hydration-specific modes, diagnosis categories, pregnancy or lactation calculations, or additional circumstances questions. Existing profile eligibility and release gates remain authoritative.
- Discuss and approve remaining product decisions and complete UX before runtime implementation. Deployment separately approved and preserves existing user data.

### Proposed measured variable (pending owner agreement)

Record manually entered volumes of non-alcoholic drinks in mL, including plain water, tea, coffee, milk and juice. No drink type selection or water-content multipliers. Exclude soups and other food. Exclude alcoholic beverages as a practical health-oriented product boundary, not because they contain no water. Beverage volume is a proxy for water obtained from drinks; the volume of a drink is not its exact water content. A beverage that also contains calories may be manually recorded in both separate trackers. Neither tracker creates, edits, deletes or imports records in the other. The same drink must only be entered once in each respective tracker; a calorie-bearing drink's fluid record does not account for its energy. No LLM or automatic classification, even for existing entries with mL units. If the owner selects plain water only instead, do not claim that a reference for all drinks applies to plain water.

Suggested Russian naming: «Питьевой режим» (feature/settings), «Выпито» (diary/statistics), «Дневная цель» (editable preference). Short explanation should name the included drinks, exclude food and explain separate food recording. Prefer water; logging a drink does not endorse it, particularly caffeinated and sugar-sweetened drinks for adolescents [23].

### Direct fluid references and recommendation

The relevant comparison is now drink-derived water / fluid intake rather than total dietary water.

| Published source / derivation | Female 14–18 | Male 14–18 | Female 19+ | Male 19+ |
| --- | ---: | ---: | ---: | ---: |
| EFSA 2010 AI × 0.8, mL/day [1] | 1600 | 2000 | 1600 | 2000 |
| Australia/NZ NHMRC published fluid AI, mL/day [21] | 1600 | 1900 | 2100 | 2600 |
| US IOM total AI × 0.8, illustrative mL/day [2] | 1840 | 2640 | 2160 | 2960 |

EFSA explicitly treats ages 14+ as adults for water AI, unlike the age branches in its energy requirements or in NHMRC/IOM water references. EFSA applies in moderate temperature and activity (PAL 1.6); its discussion describes a typical 70–80% contribution from drinks. Multiplying by 0.8 is a transparent population approximation, not an individualized diet estimate. At 70%, the EFSA values would instead be 1400 and 1750 mL/day. ESPEN independently uses the 80% calculation for older adults [11]. NHMRC publishes a separate fluid column and bases it on Australian population intake, with approximately 70% beverage contribution in children/adolescents and 75% in adults; these are directly published fluid references but not individual needs and produce an abrupt step at age 19. IOM is included for sensitivity, not to average incompatible population standards. The Russian MR [10] uses a different food/liquid-dish grouping and a restricted adult table population; its activity-specific rows cannot be mapped directly to Nutrium's four DRI activity bands. DGE [22] also publishes drink-specific guide values, with different food and metabolic-water assumptions.

Recommended candidate for discussion: EFSA-based starting goal = 0.8 × 1000 × AI_L_per_day, i.e. 1600 mL/day for females and 2000 mL/day for males aged 14+ in existing full mode, subject to all existing product eligibility/release gates. This is a fixed, evidence-informed initial preference for ordinary conditions, not a measured personal need. No arbitrary adjustment for the birthday at 19, because the source uses identical reference values. The alternative NHMRC table is defensible if age-specific published fluid AI is preferred. Do not mix authorities to create a bespoke average, or introduce a special pregnancy/lactation calculation. No fixed weight, activity, exercise, calorie-goal or weather multiplier is supported for the current inputs. The existing habitual activity and training categories do not quantify daily fluid losses. Explain that heat and strenuous exercise can increase need and the goal is editable; do not prescribe a compensatory volume. No inference of health or dehydration from percent of goal.

Proposed goal policy: set the source-based default on explicit enablement, allow manual changes and reset to the suggested reference in settings. Do not change a manual goal on profile edits or by logged intake. A profile change should only update an automatic reference prospectively; never silently overwrite historical goals. Exact effective-day semantics, input limits and validation wording remain for UX/technical review; there is no established universal oral-water upper limit. Use a sensible technical validation bound only after approval and do not call it a medical threshold. Missing or unsupported profile data must never generate a guessed personalized target.

### Existing modes and independent data

The existing restricted-mode policy (see [product requirements](product.md#profile-targets-and-restricted-use)) suppresses personal targets and comparisons in restricted mode. For the first release, propose that the optional tracker (including its onboarding offer and editable goal) be available only in the existing full mode. Restricted mode gets no water goal, reminder or comparison and no special case for pregnancy, age or disease. Whether to permit factual fluid-only logging in restricted mode remains an owner decision; hiding the complete optional feature is the simpler candidate and avoids creating an inconsistent goal-free variant. Existing legacy safeguards, including neutral diary handling in application.py, remain intact. Do not create a third user-facing mode or new risk flags. On mode restriction or user opt-out, hide/disable tracking without erasing history; on eligibility return, respect the stored explicit preference (precise restoration behavior pending design).

Use the existing diary day identity and boundary rules, while keeping fluid amounts independent of nutrition totals, food completeness, meal plans, energy observations, target adaptation and report eligibility. Diary summaries and history should show recorded, not necessarily actual, intake. A day without records is missing, not proof of zero drinking. Do not show a target on pre-enable or disabled days, and keep historical goal values stable after changes. Preserve historical fluid data on opt-out; use existing export, clear-diary, account deletion, ownership and transaction semantics. Chart granularity, quick-add amounts, correction/deletion interactions, late logging and mode transitions require detailed UX approval. No reminder, streak, automatic accounting or clinical hydration assessment is proposed for this first version.

## References

1. EFSA NDA Panel. Scientific Opinion on Dietary Reference Values for water. EFSA Journal 2010;8(3):1459. [DOI](https://doi.org/10.2903/j.efsa.2010.1459). Abstract, adult/age/life-stage AI and applicability.
2. Institute of Medicine. Dietary Reference Intakes for Water, Potassium, Sodium, Chloride, and Sulfate. 2005. [DOI](https://doi.org/10.17226/10925); [Chapter 4: Water](https://www.nationalacademies.org/read/10925/chapter/6); [summary](https://www.nationalacademies.org/read/10925/chapter/2).
3. Health Canada. [Dietary reference intakes tables: Reference values for macronutrients](https://www.canada.ca/en/health-canada/services/food-nutrition/healthy-eating/dietary-reference-intakes/tables/reference-values-macronutrients.html). Total water AI columns.
4. NHS. [Water, drinks and hydration](https://www.nhs.uk/live-well/eat-well/food-guidelines-and-food-labels/water-drinks-nutrition/). Practical beverage guidance.
5. Yamada Y et al. Variation in human water turnover associated with environmental and lifestyle factors. Science 2022;378:909–915. [DOI](https://doi.org/10.1126/science.abm8668); [full text](https://pmc.ncbi.nlm.nih.gov/articles/PMC9764345/).
6. Watanabe D et al. Determinant of factors associated with water requirement measured using the doubly labelled water method among older Japanese adults. Public Health Nutrition 2024;27:e177. [DOI](https://doi.org/10.1017/S1368980024001587). Tables 3–5 and limitations.
7. Evaluation of an estimation equation for water turnover in male collegiate sprinters based on the doubly labeled water method. European Journal of Clinical Nutrition 2026;80:197–202 (online 2025). [DOI](https://doi.org/10.1038/s41430-025-01680-4); [abstract](https://pubmed.ncbi.nlm.nih.gov/41299060/).
8. Maughan RJ et al. A randomized trial to assess the potential of different beverages to affect hydration status: development of a beverage hydration index. AJCN 2016. [PubMed](https://pubmed.ncbi.nlm.nih.gov/26702122/).
9. Killer SC et al. No evidence of dehydration with moderate daily coffee intake: a counterbalanced cross-over study in a free-living population. PLOS ONE 2014. [PubMed](https://pubmed.ncbi.nlm.nih.gov/24416202/).
10. Russian Federal Service for Surveillance on Consumer Rights Protection and Human Wellbeing. MR 2.3.1.0253-21, 22 July 2021. [Section 4.3, tables 7–8](https://sudact.ru/law/mr-2310253-21-231-gigiena-gigiena-pitaniia-ratsionalnoe/mr-2.3.1.0253-21/iv/4.3/); [full text and bibliography](https://meganorm.ru/mega_doc/dop_norm_update_30092025/0/gost_r_72206-2025_natsionalnyy_standart_rossiyskoy/0/mr_2_3_1_0253-21_2_3_1_gigiena_pitaniya_ratsionalnoe_pitanie.html).
11. Volkert D et al. ESPEN practical guideline: Clinical nutrition and hydration in geriatrics. Clinical Nutrition 2022;41:958–989. [DOI](https://doi.org/10.1016/j.clnu.2022.01.024).
12. NICE CG174. [Intravenous fluid therapy in adults in hospital, section 1.4](https://www.nice.org.uk/guidance/cg174/chapter/recommendations).
13. Use of Machine Learning to Identify Determinants of Habitual-Preformed Water Intake. Journal of Nutrition 2026. [DOI](https://doi.org/10.1016/j.tjnut.2026.101475); [PubMed](https://pubmed.ncbi.nlm.nih.gov/41825738/).
14. Validation Testing Demonstrates Efficacy of a 7-Day Fluid Record to Estimate Daily Water Intake in Adult Men and Women When Compared with Total Body Water Turnover Measurement. Journal of Nutrition 2017. [PubMed](https://pubmed.ncbi.nlm.nih.gov/28878034/).
15. Validation of Total Water Intake from the Automated Self-Administered 24-h Recall, 4-d Food Records, and a Food Frequency Questionnaire Using Doubly Labeled Water. Journal of Nutrition 2023;153:3049–3057. [PubMed](https://pubmed.ncbi.nlm.nih.gov/37660952/).
16. Outcomes in Randomized Clinical Trials Testing Changes in Daily Water Intake: A Systematic Review. JAMA Network Open 2024;7:e2447621. [DOI](https://doi.org/10.1001/jamanetworkopen.2024.47621).
17. Water Intake and Adiposity Outcomes among Overweight and Obese Individuals: A Systematic Review and Meta-Analysis of Randomized Controlled Trials. 2024. [PubMed](https://pubmed.ncbi.nlm.nih.gov/38612997/).
18. Desai AC et al. Prevention of urinary stones with hydration: a randomised clinical trial of an adherence intervention. Lancet, 21 March 2026. [PubMed](https://pubmed.ncbi.nlm.nih.gov/41864748/); NCT03244189.
19. Urinary Volume, Osmolality, and Risk of Recurrent Stones: A Secondary Analysis of a Randomized Clinical Trial. JAMA Network Open, December 2026. [PubMed](https://pubmed.ncbi.nlm.nih.gov/43131046/).
20. Hew-Butler T et al. Statement of the Third International Exercise-Associated Hyponatremia Consensus Development Conference, Carlsbad, California, 2015. [PubMed](https://pubmed.ncbi.nlm.nih.gov/26102445/).
21. Australian NHMRC and New Zealand Ministry of Health. Nutrient Reference Values, Water, [Children & adolescents and Adults tables](https://www.eatforhealth.gov.au/nutrient-reference-values/nutrients/water). Published fluid AI and derivation from national dietary surveys.
22. German Nutrition Society (DGE). [Reference values for water](https://www.dge.de/wissenschaft/referenzwerte/wasser/). Age-specific drink, food and metabolic water guide values.
23. Healthy Eating Research, expert panel representing Academy of Nutrition and Dietetics, AAPD, AAP and AHA. [Healthy Beverage Consumption in School-Age Children and Adolescents](https://healthyeatingresearch.org/research/healthy-beverage-consumption-in-school-age-children-and-adolescents-recommendations-from-key-national-health-and-nutrition-organizations/), January 2025. Beverage choice recommendations and variation in drinking needs.
