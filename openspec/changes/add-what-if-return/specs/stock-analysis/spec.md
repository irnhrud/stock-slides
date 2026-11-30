## ADDED Requirements

### Requirement: What-If Return
The system SHALL show what a given amount invested a given number of days ago would be worth today, together with its lowest value along the way and the same result for a market index.

#### Scenario: Amount is provided
- **WHEN** the author passes an amount and price history covers the requested period
- **THEN** a slide shows the invested amount, the current value with percentage change, the lowest value with its date, and the index result when index prices are available

#### Scenario: History is too short
- **WHEN** price history does not reach back the requested number of days
- **THEN** the slide is skipped with a printed explanation

#### Scenario: Backward-looking framing
- **WHEN** the slide is rendered
- **THEN** it carries a note that past returns do not promise future returns and exclude taxes, fees and currency changes
