## ADDED Requirements

### Requirement: Analysis On Request
The system SHALL reply to a chat message containing a ticker with the rendered analysis for that ticker.

#### Scenario: Valid ticker
- **WHEN** an allowed chat sends a message with a US ticker
- **THEN** the bot acknowledges the request, builds the analysis and replies with the slides and caption

#### Scenario: Ticker with amount
- **WHEN** the message contains a ticker followed by an amount
- **THEN** the reply includes the what-if slide for that amount

#### Scenario: Unknown ticker
- **WHEN** the ticker is not found in the SEC company list
- **THEN** the bot replies with a short explanation and no slides

### Requirement: Restricted Access
The system MUST process requests only from chat ids listed in the environment.

#### Scenario: Unlisted chat
- **WHEN** a message arrives from a chat that is not listed
- **THEN** the bot replies that access is restricted and performs no data loading

### Requirement: Untrusted Input
The system MUST validate the ticker against a strict pattern and MUST NOT pass chat text to a shell.

#### Scenario: Malformed message
- **WHEN** the message does not match the ticker pattern
- **THEN** the bot replies with a usage example and performs no data loading

### Requirement: Unreviewed Output Label
The system SHALL label bot replies as automatic and unreviewed and MUST exclude scenarios built from draft assumptions.

#### Scenario: Draft assumptions exist
- **WHEN** the assumptions file for the ticker is still a draft
- **THEN** the scenarios slide and the scenario line in the caption are omitted from the reply

### Requirement: First-Run Setup
The system SHALL reply with the sender's chat id and perform no data loading while no allowed chats are configured.

#### Scenario: Empty allow list
- **WHEN** a message arrives and the allow list is empty
- **THEN** the bot replies with the chat id and instructions to add it to the environment file

### Requirement: Private Checklist Delivery
The system SHALL send the author's entry checklist only to private chats.

#### Scenario: Group chat
- **WHEN** an allowed group chat requests an analysis
- **THEN** the slides and caption are sent and the entry checklist is not
