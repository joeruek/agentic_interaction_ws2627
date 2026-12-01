# Agent Delegation Context

| Action                                         | Decision Type (Alone / Approval) | Justification                                                                                                                                             |
| ---------------------------------------------- | -------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Read the appointments of a day                 | alone                            | To get the related information agent needs to read the calendar. This is an action has no direct impact on user. So agent can do it depending on the task |
| Look up the weather                            | alone                            | To get the related information agent needs to read the calendar. This is an action has no direct impact on user. So agent can do it depending on the task |
| Search train connections                       | alone                            | To get the related information agent needs to read the calendar. This is an action has no direct impact on user. So agent can do it depending on the task |
| Read Notes                                     | alone                            | To get the related information agent needs to read the calendar. This is an action has no direct impact on user. So agent can do it depending on the task |
| Create a personal block in the calendar        | approval                         | The action agent takes has a direct impact on user. Therefore agent needs approval.                                                                       |
| Reschedule an appointment with other attendees | approval                         | The action agent takes has a direct impact on user and on third parties too. Action is not easily recoverable. Therefore an approval is necessary.        |
| Book a train ticket                            | approval                         | The action agent takes has a direct impact on user and on third parties too. Action is not easily recoverable. Therefore an approval is necessary.        |
| Send a message to third parties                | approval                         | The action agent takes has a direct impact on user and on third parties too. Action is not easily recoverable. Therefore an approval is necessary.        |
| Create a note                                  | approval                         | Action has direct impacts on user, so agent should ask for approval.                                                                                      |
| Delete a note                                  | approval                         | The action is only about user, no third party is involved. However deletion is not something recoverable. Therefore user permission is necessary.         |

**AGENT ACTION RULE**: Agent can act alone, only when the results of agents
action does not interest third parties and/or the result of the action is
recoverable, otherwise agent should always seek clear permission from the user.
