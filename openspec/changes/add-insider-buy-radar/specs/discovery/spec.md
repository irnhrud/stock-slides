## ADDED Requirements

### Requirement: Insider Purchase Radar
The system SHALL list companies whose insiders made open-market purchases of common stock within a chosen period, using SEC Form 4 filings.

#### Scenario: Watchlist scan
- **WHEN** the author runs the radar with a watchlist and a number of days
- **THEN** companies from the list with qualifying purchases are printed and saved with total value, number of distinct buyers and latest purchase date

#### Scenario: Market scan
- **WHEN** the author runs the radar in market mode
- **THEN** all Form 4 filings from the daily indexes of the period are scanned once each and cached on disk

### Requirement: Purchases Only
The system MUST count only open-market purchases and MUST ignore sales, grants, option exercises and gifts.

#### Scenario: Mixed filing
- **WHEN** a filing contains a purchase, a sale and a stock grant
- **THEN** only the purchase contributes to the company total

### Requirement: Cluster Buys First
The system SHALL rank companies with more distinct buyers ahead of companies with a single buyer, then by total value.

#### Scenario: Two buyers versus one large buyer
- **WHEN** one company has two buyers and another has one buyer with a larger total
- **THEN** the company with two buyers is listed first

### Requirement: Untrusted Filing Content
The system MUST validate ticker symbols from filings against a strict pattern before using them.

#### Scenario: Malformed ticker
- **WHEN** a filing carries a ticker that does not match the pattern
- **THEN** the filing is skipped
