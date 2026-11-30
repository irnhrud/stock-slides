# stock-analysis Specification

## Purpose
Збір даних про компанію, розрахунок показників і генерація слайдів-розбору.

## Requirements

### Requirement: Fundamentals From Filings
The system SHALL compute quarterly revenue, margins, net income, cash flow and days sales outstanding from SEC XBRL company facts.

#### Scenario: Fourth quarter is not reported separately
- **WHEN** a filing reports only a full-year value and three earlier quarters
- **THEN** the fourth-quarter value is derived by subtracting the nine-month value from the full-year value

#### Scenario: Cash flow is reported year-to-date
- **WHEN** a cash-flow item is reported only cumulatively from the start of the fiscal year
- **THEN** each quarter is derived as the difference between consecutive year-to-date values

### Requirement: Missing Data Is Not Failure
The system SHALL mark a metric as "немає даних" when its inputs are absent and MUST NOT count it as a failed check.

#### Scenario: Debt is not reported
- **WHEN** no debt concept is present in the company facts
- **THEN** the debt-to-EBITDA row has status nodata and is excluded from the "N із M" total

### Requirement: Quality Checklist
The system SHALL evaluate six trailing-twelve-month quality thresholds and report how many are met.

#### Scenario: All inputs present
- **WHEN** revenue, earnings, free cash flow, ROIC, debt and share count inputs are available
- **THEN** each threshold is reported as pass or fail with its value and rule

### Requirement: Red Flags
The system SHALL evaluate eight rule-based warning signs with thresholds defined in one editable place.

#### Scenario: Cash lags profit
- **WHEN** operating cash flow over twelve months is below 80% of net income
- **THEN** the "Гроші відстають від прибутку" flag is raised with the ratio shown

### Requirement: Author Scenarios
The system SHALL compute bear, base and bull price scenarios only from an assumptions file edited by the author.

#### Scenario: First run
- **WHEN** no assumptions file exists
- **THEN** a draft file is created and the scenarios slide is labelled as a draft

#### Scenario: Draft assumptions
- **WHEN** the assumptions file is still marked as draft
- **THEN** the scenario result is excluded from the summary slide and the post caption

### Requirement: Optional Market Data
The system SHALL treat analyst consensus, insider, holder and option data as optional and continue when any of them fails to load.

#### Scenario: One block fails
- **WHEN** a single Yahoo data block raises an error
- **THEN** the error is printed, the related slide or card is omitted, and all other slides are produced

### Requirement: Slides And Caption
The system SHALL render one PNG per available section plus a text caption, each carrying the disclaimer.

#### Scenario: Section without data
- **WHEN** a section is absent from the JSON
- **THEN** its slide is not rendered and slide numbering stays continuous

### Requirement: No Investment Recommendations
The system MUST NOT output buy or sell verdicts, entry prices or promised returns on slides or in captions.

#### Scenario: Scenario slide
- **WHEN** scenarios are rendered
- **THEN** the slide shows assumptions and resulting annual return with a note that it is arithmetic, not a forecast
