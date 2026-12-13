# TODO

## Appearance integration (after independent design sessions)

- [ ] Explore a Mini App design variant using the [Liquid Glass theme](https://github.com/bilalgursen/liquid-glass). Prototype the visual treatment on the shared Mini App architecture if the idea is approved.

- [ ] Integrate four permanent A–D presentations from the shared baseline. Implement the polished animated selector exclusively in main Settings («Оформление»); verify state preservation, style isolation and physical Telegram clients. Public names, initial selection, assignment, account preference synchronization, revised comparison telemetry and survey policy need separate owner decisions. See [design-development.md](docs/design-development.md).

## Deferred features

- [ ] **Integrated water intake tracking** — deferred until the existing Nutrium functionality is polished.

  Preferred direction (owner, 2026-12-09): integrate water tracking into the existing nutrition ecosystem rather than provide a separate drinking-regimen diary. Extend LLM-assisted food recognition to estimate water contributed by drinks, foods and prepared dishes, and support fast manual logging of consumed water or other drinks. Aim for maximum useful automation with minimal user effort, without duplicate counting or unnecessary architectural complexity. Determine the exact tracked quantity, handling of uncertain or missing water-content estimates, scientific reference and recognition reliability before implementation.

  Retain the earlier independent-tracker proposal as a starting point for future product and UX discussion: optional and disabled by default; a simple opt-in screen after onboarding (no extra profile questions); an on/off setting; a compact diary tile with quick-add and correction controls; an editable daily goal with a scientifically justified default and reset option; and a statistics bar chart with historical goal references. Preserve records when disabled. The previous EFSA-based drink-only starting values (1,600 mL/day for females and 2,000 mL/day for males aged 14+) were provisional; they must not be reused unchanged if the integrated metric includes water from food. Retain the existing two user-facing modes and avoid separate pregnancy/lactation calculations or additional risk questions.

  Background: [water intake research](docs/water-tracking-research.md), including the original isolated-tracker concept. Revisit scientific methodology, scope, data integrity, recognition accuracy and UX with the owner before implementation. This backlog item is not an approved implementation specification. No runtime work or deployment is currently authorized.

- [ ] **Expand the barcode product catalogue** — deferred (owner, 2026-12-10). Improve coverage of Russian-market products in particular. Evaluate additional product databases against a representative sample of Russian retail barcodes, comparing match rate, completeness and accuracy of nutrition values, licensing, API cost and reliability. Consider a complementary source or a carefully validated local catalogue only after this review. Keep Open Food Facts as the current source; do not connect new services or store unverified LLM estimates as authoritative product facts.

## Contextual education and help

- [ ] **Contextual explanations throughout Nutrium** — owner proposal (2026-12-10), inspired by Apple Health. Provide concise, optional explanations alongside relevant metrics, screens and onboarding questions, using unobtrusive inline text or an information button (i). Explain what a metric means, how to interpret it, why a particular question is needed for the calculation, and relevant methodological limitations. Examples include weight, calories, energy expenditure and individual nutrition goals. Collect the same explanations in the existing “Подробнее о Nutrium” section, preferably from a shared content source to avoid divergent wording. Keep the primary interface uncluttered; do not introduce a mandatory tutorial or change the scientific questionnaire or methodology. Review the content, placement and interaction model with the owner before implementation.

## Legal and regulatory review

- [ ] **Comprehensive legal review of Nutrium.** Conduct a thorough, systematic assessment of the entire product and its operation under all applicable jurisdictions and regulations. Establish which obligations apply, identify legal risks and gaps, and verify compliance against current authoritative sources. Cover, among other relevant areas, personal and health-related data, privacy and consent, minors, nutrition and health advice, potential medical-device classification, AI and third-party data processing, consumer protection, subscriptions and payments, legal documents, and data retention and deletion. Document the legal basis, conclusions, unresolved questions and required remediation; obtain qualified legal review where necessary. Treat this as a substantive legal workstream, not a superficial checklist or a disclaimer-writing task.
