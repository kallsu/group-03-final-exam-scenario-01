# S01 · Building Management

A university wants to reduce energy use while keeping rooms comfortable and safe. Build a simulated multi-room system for facilities staff that applies automatic schedules and supports authorised remote control. Connect every scenario sensor to an actuator and show the resulting effect in the simulation and the dashboard. Use synthetic IDs and readings.

The [Lesson 11 baseline](README.md#start-the-stack) accepts temperature, PM2.5, smoke and gas-leak readings, and provides manual simulated air-conditioner and fan control after registration. It does not implement S01 automatic building rules.

The [synthetic case matrix](fixtures/scenario-cases.yml) specifies repeatable examples. Adapt its domain inputs to your documented device and MQTT contracts while preserving the expected behaviours.

Use the US and AC codes in issues and pull requests. Use the S01 identifiers shown in each section when citing the case matrix or completing YAML evidence.

## US-01 · Temperature-based cooling

Fixture and evidence ID `S01-TEMP`.

```gherkin
Feature: US-01 Temperature-based cooling
  As a facilities operator
  I want to cool each room automatically when it gets too warm
  So that I can keep occupants comfortable without affecting other rooms

  Scenario: AC-01 Temperature-based cooling
    Given Room A and Room B have known temperatures and cooling is off
    When Room A reports 31 °C, above the 28 °C trigger
    Then the processed reading appears on the dashboard
    And cooling starts in Room A and later readings fall there
    And Room B remains unaffected by Room A's command
```

Baseline accepts temperature and has manual cooling feedback. Add the rule and observe the command, feedback and later reading.

## US-02 · Humidity-based ventilation

Fixture and evidence ID `S01-HUM`.

```gherkin
Feature: US-02 Humidity-based ventilation
  As a facilities operator
  I want to ventilate a room when humidity rises above its threshold
  So that I can restore comfortable conditions

  Scenario: AC-02 Humidity-based ventilation
    Given Room B ventilation is off
    When Room B reports 75% humidity, above the 65% trigger
    Then the system stores the reading and starts Room B ventilation
    And the dashboard shows lower humidity in Room B
```

Baseline rejects humidity. Add the sensor, storage, rule and simulator feedback.

## US-03 · Occupancy-based lighting

Fixture and evidence ID `S01-OCC`.

```gherkin
Feature: US-03 Occupancy-based lighting
  As a facilities operator
  I want to switch off lighting in rooms that stay empty
  So that I can reduce unnecessary light runtime

  Scenario: AC-03 Occupancy-based lighting
    Given a room's light is on and its occupancy timer is clear
    When the room stays empty for five simulated minutes
    Then the system stores the occupancy transitions
    And the light turns off at the timeout and the dashboard shows its state and reduced runtime
```

Baseline has neither occupancy telemetry nor lights. Add both and the timeout.

## US-04 · Power limit and load shedding

Fixture and evidence ID `S01-ENERGY`.

```gherkin
Feature: US-04 Power limit and load shedding
  As a facilities operator
  I want to shed discretionary loads when a room exceeds its power limit
  So that I can reduce demand while keeping essential equipment running

  Scenario: AC-04 Power limit and load shedding
    Given essential and discretionary loads are running
    When the room's power draw exceeds 600 W
    Then the system stores the reading and switches off only the mapped discretionary load
    And the dashboard shows reduced aggregate draw
```

Baseline does not accept power samples or switch discretionary loads. Add monitoring, selection and feedback.

## US-05 · Room schedules

Fixture and evidence ID `S01-SCHEDULE`.

```gherkin
Feature: US-05 Room schedules
  As a facilities operator
  I want to apply opening and closing schedules
  So that I can keep room equipment in the intended state outside occupied hours

  Scenario: AC-05 Room schedules
    Given room rules and a schedule are active
    When the configured opening or closing boundary is crossed
    Then the dashboard shows the schedule decision and the correct actuator state
    And the system persists an observation or audit event
```

Baseline has no schedules. Document the clock, timezone and precedence with automation and manual control.

## US-06 · Authorised remote control

Fixture and evidence ID `S01-ACCESS`.

```gherkin
Feature: US-06 Authorised remote control
  As a facilities operator
  I want to restrict remote commands to authorised operators
  So that I can prevent viewers from changing equipment state

  Scenario: AC-06 Authorised remote control
    Given the operator and viewer are separate simulated roles
    When each role sends the same remote command
    Then the backend allows the operator's command and records its outcome
    And the backend denies the viewer's command, records metadata and leaves actuator state unchanged
```

Baseline controls are public within the local demo. Add enforceable command permissions and safe denial.

## US-07 · Device alerts and recovery

Fixture and evidence ID `S01-ALERT`.

```gherkin
Feature: US-07 Device alerts and recovery
  As a facilities operator
  I want to see when a device disconnects or an acknowledgement goes stale
  So that I can avoid acting on an unconfirmed state

  Scenario: AC-07 Device alerts and recovery
    Given a monitored room and its actuator are online
    When a device disconnects or its acknowledgement goes stale
    Then the dashboard displays an alert and the system records safe diagnostics
    And the system leaves the command outcome unconfirmed and shows recovery after reconnection
```

Baseline can show stale and unknown actuator state. Extend to scenario alerts and recovery.

## US-08 · Cost and energy comparison

Fixture and evidence ID `S01-COST`.

```gherkin
Feature: US-08 Cost and energy comparison
  As a facilities manager
  I want to compare the prototype with the baseline
  So that I can decide whether the expected savings justify the investment

  Scenario: AC-08 Cost and energy comparison
    Given the same room load, occupancy timeline and measurement procedure can be replayed
    When the baseline and prototype runs are compared
    Then the report presents comparable results with units
    And it records installation and operating costs, assumptions and supported energy savings
```

Baseline supplies a reference run. Supply your comparison and evidence.

## Four reliability cases

Reliability cases test how the system behaves when a message is repeated or invalid, or when a dependency becomes unavailable. They check what the system stores, what it reports to users and operators, and whether normal operation resumes after recovery. Record the trigger, observation, diagnosis, rerun result and contributor for each case in `evidence/debugging.yml` using the [student guide](STUDENT-GUIDE.md#required-evidence-to-write).

### F-01 · Duplicate telemetry

```gherkin
Feature: Handle duplicate telemetry
  Scenario: F-01 Repeated delivery of the same event
    Given the system is in a clean test state
    When the same valid event UUID and payload are published twice with MQTT QoS 1
    Then there is one raw event identity and one processed SQL result
    And the trace identifies the second delivery as a duplicate
```

Inspect the raw event, processed result and traces by UUID. Use a fresh UUID for each repeat of the case.

### F-02 · SQL write interruption

```gherkin
Feature: Recover from a SQL write interruption
  Scenario: F-02 Process a new event after SQL write access returns
    Given the SQL writer dependency is offline in an isolated test
    When event A is published during the outage
    And the dependency is restored and event B is published
    Then event B is processed exactly once
    And the outcome for event A is traceable as replayed or failed
```

Correlate the write failure with event A and confirm recovery using event B. The Lesson 11 baseline traces or logs lost writes and does not replay them. Leave SQL available and use fresh UUIDs for the rerun.

### F-03 · Invalid telemetry

```gherkin
Feature: Reject invalid telemetry
  Scenario: F-03 A numeric metric arrives with a string value
    Given there is no stored result for the event UUID
    When a numeric metric is published with a string value
    Then validation rejects the event
    And no raw event or processed SQL row exists for that UUID
    And a safe rejection trace is available
    When the corrected event is published with a fresh UUID
    Then the system accepts and processes it
```

Query by UUID to verify that the invalid event was never stored. Inspect the rejection trace and use the fresh UUID to verify the corrected event.

### F-04 · History read interruption

```gherkin
Feature: Report and recover from a history read interruption
  Scenario: F-04 History becomes unavailable and then returns
    Given history contains a known event
    When the history-read dependency is interrupted and history is requested
    Then the API returns HTTP 503 with a safe error response
    And the dashboard shows a retrieval error
    When the dependency is restored and history is requested again
    Then the request succeeds and returns the known event
```

Record the HTTP status, dashboard state and log reference. After restoration, verify the same event in history.

Use the same UUID through a single telemetry case. Keep the starting database and simulated clock state consistent for repeat tests. Record the raw payload, processed SQL result, dashboard output, actuator effect or failure, and the exact reset condition. Recheck the dashboard using a smartphone viewport, including navigation, data/units, controls, alerts and error feedback.

The device-to-dashboard flow and observed control support CLO2. Comparable impact and installation cost support CLO3. Failure diagnosis and successful reruns support CLO4. Role enforcement, data minimisation and traceable teamwork support CLO5.
