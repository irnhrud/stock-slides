## ADDED Requirements

### Requirement: Sector Balance Report
The system SHALL report the share of each sector in a listed portfolio, concentration warnings and the sectors that are absent.

#### Scenario: Positions with amounts
- **WHEN** the author lists tickers with dollar amounts
- **THEN** sector shares are weighted by those amounts

#### Scenario: Positions without amounts
- **WHEN** the author lists tickers only
- **THEN** all positions are weighted equally

#### Scenario: Unknown sector
- **WHEN** a ticker's sector cannot be determined
- **THEN** it is listed as unknown and excluded from sector shares

### Requirement: Candidate Screening
The system SHALL list companies from selected absent sectors ordered by quality thresholds met minus red flags raised.

#### Scenario: Insufficient data
- **WHEN** fewer than four quality thresholds can be evaluated for a company
- **THEN** the company is excluded from the list

#### Scenario: Poorly fitting sector
- **WHEN** candidates are listed for financials, real estate or utilities
- **THEN** a warning states that the quality thresholds fit these sectors poorly

### Requirement: Screening Is Not Advice
The system MUST present candidates as a list for further study and MUST NOT output amounts to buy, target weights or buy wording.

#### Scenario: Report footer
- **WHEN** the report is printed or saved
- **THEN** it states that the list is a screen, not a recommendation, and that it ignores funds, bonds, cash and personal goals
