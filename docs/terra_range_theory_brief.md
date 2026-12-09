![Terra Range logo](terra_range_logo_small.jpg)

# Terra Range: Theory of Change and Opportunity Brief

**Draft for discussion | Marsabit County, Kenya | 4 December 2026**

## Executive summary

Terra Range is a proposed rangeland monitoring and response-support platform for Marsabit County. It combines satellite observations, climate data, water-point information, population and food-security indicators, and field verification to show where conditions are changing and who may be exposed. It then routes reviewed signals to county and ward responders through an auditable workflow.

The underlying problem is not a lack of drought information. Kenya's National Drought Management Authority (NDMA) already operates a Drought Early Warning System that combines remotely sensed and socio-economic information in monthly county bulletins. The opportunity for Terra Range is to make that information easier to inspect at sub-ward scale, connect environmental stress with people and resource access, and move a signal through verification to a recorded action. It should complement NDMA and FEWS NET analysis, not claim to replace either.

Terra Range is at pilot-design/prototype stage in this repository. It has **no measured user reach, validated forecast skill, response-time improvement, avoided loss, or attributable livelihood impact yet**. This brief therefore distinguishes observed context from platform specifications and proposes an evaluation plan instead of presenting hypothetical benefits as achieved results.

## 1. The problem Terra Range addresses

### 1.1 A large, sparsely populated, climate-sensitive operating area

Marsabit County covers **70,944.1 km²** and had **459,785 residents** in the 2019 Kenya Population and Housing Census, or about **6 people per km²**. These are the official 2019 census figures, not a current population count. The county's very low average density and large area make it important to know where stress is concentrated; a county-wide average can conceal substantial local variation. [KNBS, 2019 Census, Volume I](https://www.knbs.or.ke/wp-content/uploads/2023/09/2019-Kenya-population-and-Housing-Census-Volume-1-Population-By-County-And-Sub-County.pdf)

Pastoral livelihoods depend on variable rainfall, pasture, browse, and water availability. When these resources deteriorate, households and livestock may need to travel farther, livestock condition and production can fall, and food and income access can worsen. These effects are spatially uneven and unfold over time, so a useful operational picture must combine environmental conditions with access and livelihood context.

### 1.2 A severe historical cost benchmark

Kenya's 2008–2011 drought affected **3.7 million people**, caused **US$12.1 billion** in damages and losses, and required more than **US$1.7 billion** for recovery and reconstruction, according to the World Bank's Kenya Climate Risk Country Profile, citing the post-disaster needs assessment. These are historical, country-level figures. They show the scale of drought exposure; they are **not** an estimate of losses in Marsabit alone or of losses Terra Range could prevent. [World Bank, Climate Risk Country Profile: Kenya](https://climateknowledgeportal.worldbank.org/sites/default/files/2021-05/15724-WB_Kenya%20Country%20Profile-WEB.pdf)

### 1.3 Practical information and coordination gaps

Existing systems already monitor drought conditions. NDMA tracks biophysical, production, access, and utilisation indicators and publishes monthly county drought phases. This is an important foundation and a potential validation partner. [NDMA Drought Early Warning System overview](https://knowledgeweb.ndma.go.ke/Content/LibraryDocuments/National_DEW_Bulletin_January_202620260217011002.pdf)

Terra Range is designed around four narrower gaps that can be tested with county and ward users:

1. **Within-ward differences:** county or ward summaries can hide which parts of a ward are experiencing stress. The proposed analysis grid is 5 km by 5 km. It provides a consistent way to display sub-ward patterns, while retaining the limits of the source data. For example, CHIRPS rainfall is about 5.5 km at native resolution; placing it on a 5 km grid does not make it more precise.
2. **Disconnected evidence:** vegetation, rainfall, water, population, market and food-security information may be held in different products or updated on different schedules. Terra Range is designed to show these inputs together with their source, date, coverage and quality status.
3. **Exposure and access context:** a stressed location alone does not indicate who may be affected or whether mapped water is reachable. Terra Range estimates population exposure from ward census totals and a settlement-weighted distribution, and derives species-specific water reachability from mapped water points. These are estimates and must be field checked; mapped access is not proof a source is functional, socially available or safe.
4. **Signal-to-action traceability:** a map or bulletin does not by itself show whether a signal was reviewed, verified, rejected, acted on or communicated. The proposed workflow records those stages and supports field verification and consent-based messages to professional responders.

An official NDMA example illustrates why the information needs context and time stamps. In its **February 2025 Marsabit bulletin**, NDMA reported an average livestock return trekking distance from grazing areas to water points of **19.1 km**, up from **17.7 km** the prior month. This is a dated county monitoring observation, not a current condition and not a value independently measured by Terra Range. [NDMA Marsabit County Drought Early Warning Bulletin, February 2025](https://knowledgeweb.ndma.go.ke/Content/LibraryDocuments/Marsabit_DEW_Bulletin_February_202520250324124444.pdf)

## 2. The proposed solution, step by step

### 2.1 Observe environmental change

- Process MODIS NDVI vegetation observations (250 m source, 16-day composites) and CHIRPS rainfall (about 5.5 km source resolution).
- Compare observations with a seasonal historical baseline and calculate indicators such as 3-month Vegetation Condition Index (VCI3), rainfall anomalies and Standardized Precipitation Index (SPI).
- Use the 5 km analysis grid to align data layers and show within-ward variation. The cell size is an analysis/reporting choice, not a claim that every input is accurate to 5 km.
- Carry valid-data coverage and missingness through the outputs. A missing or poor-quality input remains missing; it is not converted to zero.

### 2.2 Add water, livelihood and population context

- Combine mapped water points from sources such as WPdx, OpenStreetMap, county records and WRA, preserving whether a point is reported or verified.
- Estimate terrain-adjusted travel time and species-specific reachability using configured seasonal assumptions. Display verification recency and clearly label access as derived rather than confirmed.
- Use KNBS ward population totals as control totals and WorldPop to distribute those totals spatially. Population values between census years are estimates, not head counts.
- Where reliable inputs exist, display vulnerability components such as livelihood dependence, water access, food security, livestock condition and terms of trade. Keep exposure and vulnerability separate and show component coverage.
- Summarise conditions over mapped grazing areas and corridors descriptively. Do not predict herd destinations or movement.

### 2.3 Review and verify signals

Rule-based alerts can highlight persistent stress (for example, VCI3 below a configured threshold for consecutive observations) when data completeness is sufficient. Each signal should show its inputs, thresholds, date, coverage and methodology version. A trained county or partner reviewer decides whether to request a field check. A KoboToolbox form can return observations to the case record. A signal is a prompt for attention, not a probability, diagnosis or automatic response decision.

### 2.4 Deliver an approved advisory and record the result

After human review, professional responders can receive an approved advisory through the channels selected for the pilot (for example, an NDMA/County Steering Group meeting, SMS or WhatsApp). The delivery layer supports registration, language preference, channel-specific consent, delivery status, retries and opt-out. The initial design excludes bulk community messaging and conflict-related content. The case record can then track whether the advisory was received and what action followed.

### 2.5 Resource scarcity and conflict sensitivity

Terra Range can monitor **resource stress**; it cannot determine that scarcity caused a conflict. Its environmental indicators can show persistent rainfall deficit, declining vegetation condition, increasing travel time to mapped water, low or stale water-point verification, and concentration of exposure around stressed grazing areas. These are prompts for checking conditions and coordinating a response. They do not identify a group as a threat, forecast violence, infer an impending clash, or establish who has rights to a resource.

This distinction matters in Marsabit. An International Alert conflict-sensitivity assessment conducted in November 2023 engaged **88 stakeholders** through focus groups, interviews and a workshop. It identified **more than 20 conflict hotspots in the Lake Turkana East study area** and described natural-resource-based, ethno-political and culturally driven conflict dynamics. Competition over grazing and water was among the reported drivers, alongside boundary disputes, political competition and cultural practices. The hotspot figure is bounded to that assessment area and method; it is not a county-wide count or a live conflict-risk map. [International Alert, Marsabit County conflict-sensitivity assessment (2024)](https://www.international-alert.org/publications/conflict-sensitivity-assessment-marsabit-county-kenya/)

Terra Range's role in peacebuilding should therefore be **supporting locally led prevention and coordination**, not resolving disputes itself:

1. Provide a shared, dated picture of environmental conditions and their uncertainty for authorized county and community institutions.
2. Let legitimate local actors—including relevant peace committees, elders, women and youth representatives, ward administrators and resource managers—interpret the information together, including their own access rules and customary calendars.
3. Support neutral verification and agreed, non-coercive preparedness steps, such as checking water-point functionality, convening resource-sharing discussions, or updating a locally agreed grazing and water-use plan.
4. Record decisions, responsible actors and follow-up, while allowing affected communities to challenge inaccurate or harmful interpretations.

Resource scarcity can be worsened by drought, but conflict also has governance, political, historical and cultural drivers. Any specific mediation or resource-sharing agreement must be led by trusted local peacebuilding actors with consent and appropriate safeguards. Terra Range should not publish sensitive routes, water points, identities or incident locations to a general audience, and environmental or vulnerability layers must never be used to justify restricting movement or access.

## 3. Theory of change

| Stage | Terra Range contribution | What must also be true |
|---|---|---|
| Inputs | Earth observation, rainfall, water, population and livelihood data; geospatial pipeline; county and ward reviewers; field partners | Data are sufficiently current, licensed and complete; local users trust the process |
| Activities | Align indicators on a grid; estimate exposure/access; publish provenance and coverage; review alerts; assign verification; deliver approved advisories | Thresholds and seasonal assumptions are agreed and tested; staff have time and connectivity |
| Outputs | Dated maps and ward summaries; documented alerts; verification records; reviewed advisories and delivery logs | Information is understandable and reaches a responsible decision-maker |
| Near-term outcomes | Earlier identification of locations that merit checking; better-targeted field verification; clearer coordination and follow-up | Responders can act, and there are resources or services to mobilise |
| Longer-term contribution | More timely preparedness and resource decisions may help reduce avoidable livelihood stress and response costs | Effective actions occur early enough and are appropriate; evaluation accounts for weather, policy, aid and other factors |

The platform can plausibly improve the **information and coordination steps** in this chain. It cannot alone create water, pasture, veterinary care, cash assistance or market access, and it cannot claim to prevent drought losses without a rigorous evaluation.

## 4. Competitive position and advantage

### 4.1 Position relative to existing systems

| System or alternative | Established role | Terra Range's proposed complementary role |
|---|---|---|
| NDMA Drought Early Warning System | National and county monitoring across biophysical, production, access and utilisation indicators; monthly county drought phase and bulletins | More interactive sub-ward exploration, explicit cell-to-ward coverage, and a traceable digital route from a signal to field verification and follow-up |
| FEWS NET | Regional food-security monitoring, analysis and outlooks using satellite, climate, market and field evidence | Local operational views for Marsabit responders, including configurable water-point and grazing-area context and a case workflow |
| Static maps, spreadsheets and separate data feeds | Familiar tools for individual datasets and reporting | One reproducible view that preserves dates, source lineage, missing-data status and methodology versions across layers |

NDMA's system already uses remotely sensed and socio-economic information; FEWS NET also combines satellite and field evidence. Terra Range should not claim those capabilities as unique. Its defensible advantage, if demonstrated, is the **integration of sub-ward spatial analysis with transparent data quality, local verification and an auditable last-mile response loop**. That proposition needs user testing and a side-by-side workflow comparison before it can be treated as a proven advantage. [NDMA system overview](https://knowledgeweb.ndma.go.ke/Content/LibraryDocuments/National_DEW_Bulletin_January_202620260217011002.pdf) · [FEWS NET agroclimatology data](https://fews.net/data/agroclimatology-data)

### 4.2 Differentiators built into the design

- **Sub-ward consistency:** a nominal 5 km grid gives analysts a common spatial unit for overlaying environmental conditions and resource access. The project README estimates roughly **2,800 cells before masking** across the Marsabit county footprint; the exact operational count depends on boundary intersections and masks.
- **Evidence in view:** each derived score is intended to expose its components, weights, completeness, source and method version.
- **Designed for validation:** vegetation classifications are compared against NDMA-published vegetation classes; lagged rainfall signals are excluded from alerts unless out-of-sample skill supports their use; water-access estimates are compared with field observations.
- **Safeguards by architecture:** restricted conflict data is separated; sensitive reports are not used to generate automatic conflict alerts; population exposure is aggregated; community messaging is not part of phase one.
- **Operational handoff:** alerts can be assigned, checked, substantiated or rejected, actioned, closed and communicated, leaving a review history.
- **Conflict-sensitive use:** resource-stress outputs can inform dialogue and preparedness only through authorized, inclusive local processes; conflict-event data remains separate and restricted.

## 5. Impact in numbers: what is known and what must be measured

### 5.1 Verified context and design scale

| Measure | Figure | Interpretation |
|---|---:|---|
| Marsabit population | 459,785 (2019 census) | Official census baseline; not current population |
| Marsabit land area | 70,944.1 km² | Official census publication figure |
| Average population density | 6 people/km² | County average; settlement is uneven |
| Nominal analysis cell | 5 km × 5 km = 25 km² | Grid specification; not native precision for all datasets |
| Nominal grid scale | Roughly 2,800 cells before masking | Project design estimate, not a count of populated or valid-data cells |
| Historical national drought benchmark | 3.7 million people affected; US$12.1 billion damages/losses; >US$1.7 billion recovery needs (2008–2011) | National historical loss context, not Terra Range's addressable or avoidable impact |
| Dated water-access context | 19.1 km average livestock return trek to water (February 2025), versus 17.7 km in January 2025 | NDMA-reported observation for that reporting period; not current and not independently validated by Terra Range |
| Conflict-sensitivity evidence | 88 stakeholders; 20+ reported hotspots (November 2023 assessment) | International Alert study focused on Lake Turkana East; qualitative assessment, not a county-wide incident total or current risk measure |

### 5.2 Pilot outcome measures to establish

The following should be reported for every evaluation period, with baseline and denominator. Numerical targets should be agreed with NDMA, Marsabit County and pilot users **before** live evaluation; the current repository provides no evidence for defensible target values.

| Outcome area | Measure and unit | How to measure |
|---|---|---|
| Spatial coverage | % of unmasked area and % of wards with valid, current indicators | Valid area / eligible area; report by input layer and period |
| Indicator agreement | Agreement rate and confusion matrix for Terra Range vegetation classes vs NDMA vegetation classes | Compare over a pre-agreed 12–24 month period, with spatial coverage and disagreements documented |
| Anticipatory skill | Cross-validated R², probability of detection (POD), false alarm ratio (FAR), critical success index (CSI), Heidke skill score (HSS), and lead time in days or composites | Spatial-block and leave-one-year-out validation; do not use lag signal in alert rules if it lacks meaningful out-of-sample skill |
| Water estimates | Mean absolute error in km or hours; % of mapped points with recent field verification | Compare estimated routes/access with field checks and NDMA sentinel observations; distinguish source functionality from mapped proximity |
| Verification workflow | Median hours/days from signal to review, assignment and field response; % of assigned checks completed | Timestamped case history, with a clear denominator and exclusions |
| Delivery | Number of opted-in professional recipients; send, delivery and failure rates by channel and language | Provider callbacks and consent registry; delivery rate must not be confused with population reach |
| Decision use | % of reviewed alerts that produce a documented decision or action; user task completion and comprehension | Case closure records plus structured user walkthroughs/interviews |
| Humanitarian or economic impact | Change in agreed livelihood, service-access or response-cost outcome | Requires a comparison strategy and adjustment for rainfall, assistance and other factors; do not attribute a change to Terra Range from a simple before/after comparison |

Suggested first evaluation: establish a pre-deployment baseline, agree operational definitions with users, then evaluate one full seasonal cycle. Report output counts separately from outcome changes. Any avoided-loss estimate must show the counterfactual, unit values, uncertainty and attribution assumptions.

## 6. Risks and constraints

- **Resolution is not precision:** 5 km cells organise analysis but cannot improve the native resolution or quality of source data.
- **Remote sensing is a proxy:** NDVI indicates vegetation greenness/condition, not forage biomass, carrying capacity or livestock health.
- **Water layers can be stale:** a mapped water point may be broken, inaccessible, unsafe or unavailable in the current season.
- **Population is estimated between censuses:** ward control totals and gridded allocation should always retain reference year and estimation labels.
- **A composite can hide disagreement:** show components, completeness and sensitivity; withhold composites when key inputs are missing or unstable.
- **Alerts can create fatigue or harm:** validate thresholds, record false alarms, require human review and never use environmental stress as a proxy for conflict probability.
- **Conflict framing can stigmatize communities:** scarcity maps can expose resources or imply collective blame. Apply access controls, generalize sensitive geography, involve local reviewers, document uncertainty and provide a correction route.
- **Scarcity is not a complete explanation:** resource pressure may coincide with conflict, but the platform cannot establish causation or resolve political, historical and governance disputes.
- **Information is not response capacity:** a timely alert does not guarantee staff, budget, water trucking, veterinary services or other action.
- **Pilot evidence is incomplete:** the project is designed for Marsabit but data ingestion, validation, user acceptance and impact measurement remain prerequisites for credible claims.
- **Method version needs confirmation:** repository configuration refers to a 2001–2020 baseline, while the README also describes a 2001–2025 default. The pilot must choose and document the actual baseline before publishing indicator values.

## 7. Closing proposition

Terra Range's case is that an integrated, explainable spatial picture can help Marsabit responders answer three linked questions sooner and with clearer evidence: **where are conditions changing, who may be exposed, and what needs verification or action now?** Its planned grid, multi-source indicator set and review-to-delivery workflow offer a concrete way to test that proposition. The strongest impact claim available today is the scale of the problem and the scale at which the proposed system is designed to operate. Claims about earlier action, better targeting or avoided losses must wait for measured pilot results.

## Sources and project references

- Kenya National Bureau of Statistics, [2019 Kenya Population and Housing Census, Volume I](https://www.knbs.or.ke/wp-content/uploads/2023/09/2019-Kenya-population-and-Housing-Census-Volume-1-Population-By-County-And-Sub-County.pdf).
- National Drought Management Authority, [National Drought Early Warning Bulletin, January 2026 (system overview)](https://knowledgeweb.ndma.go.ke/Content/LibraryDocuments/National_DEW_Bulletin_January_202620260217011002.pdf).
- National Drought Management Authority, [Marsabit County Drought Early Warning Bulletin, February 2025](https://knowledgeweb.ndma.go.ke/Content/LibraryDocuments/Marsabit_DEW_Bulletin_February_202520250324124444.pdf).
- International Alert, [Conflict sensitivity assessment in Marsabit County, Kenya (2024)](https://www.international-alert.org/publications/conflict-sensitivity-assessment-marsabit-county-kenya/).
- World Bank Group, [Climate Risk Country Profile: Kenya](https://climateknowledgeportal.worldbank.org/sites/default/files/2021-05/15724-WB_Kenya%20Country%20Profile-WEB.pdf).
- FEWS NET, [Agroclimatology data](https://fews.net/data/agroclimatology-data).
- Terra Range repository: [README](../README.md), [methodology](methodology.md), [pilot configuration](../config/pilot.yaml), [indicator configuration](../config/indicators.yaml), [data sources](../config/sources.yaml), and [last-mile delivery design](../last_mile.md).
