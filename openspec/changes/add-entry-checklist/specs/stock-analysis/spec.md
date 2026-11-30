## ADDED Requirements

### Requirement: Private Entry Checklist
The system SHALL evaluate the author's entry conditions on current figures and show the result only to the author.

#### Scenario: Conditions evaluated
- **WHEN** data for a ticker is collected
- **THEN** each condition is printed as met, unmet or without data, with the values behind it

#### Scenario: Draft scenario assumptions
- **WHEN** the scenario assumptions are still a draft
- **THEN** the entry-price condition is reported as without data

#### Scenario: Not published
- **WHEN** slides and the caption are rendered
- **THEN** neither contains the entry checklist or an entry price
