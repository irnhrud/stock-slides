## ADDED Requirements

### Requirement: Publish To Telegram
The system SHALL send the rendered slides of one ticker as a single album with the caption to a configured Telegram chat.

#### Scenario: Successful publish
- **WHEN** slides and a caption exist for the ticker and all pre-publish checks pass
- **THEN** one album is sent with the caption attached to the first image

#### Scenario: Dry run
- **WHEN** the command is run with the dry-run option
- **THEN** the files and caption that would be sent are printed and no request is made

### Requirement: Pre-Publish Checks
The system MUST refuse to publish when the content is not ready for readers.

#### Scenario: Draft scenarios
- **WHEN** the scenario assumptions are still marked as draft and a scenarios slide exists
- **THEN** publishing stops with a message naming the assumptions file

#### Scenario: Stale data
- **WHEN** the price date in the data file is older than the configured number of days
- **THEN** publishing stops and asks to refresh the data

#### Scenario: Missing disclaimer
- **WHEN** the caption does not contain the disclaimer text
- **THEN** publishing stops

### Requirement: Secret Handling
The system MUST read the bot token only from the environment and MUST NOT write it to any file or log.

#### Scenario: Token is absent
- **WHEN** the token environment variable is not set
- **THEN** the command exits with an instruction on how to set it
