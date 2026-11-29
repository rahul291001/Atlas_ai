"""All ORM models. Importing this package registers every table on Base.metadata."""

from atlas.models.automation import JobRun, ScheduledJob
from atlas.models.career import Application, GeneratedDoc, Job, JobAnalysis, Resume
from atlas.models.core import Approval, AuditEvent, Conversation, MemoryItem, Message, Notification, Task
from atlas.models.finance import Account, CategoryRule, StatementImport, Transaction
from atlas.models.growth import (
    Budget, Goal, Habit, HabitCheck, InterviewSession, Invoice, Lead, VaultChunk, VaultDoc, Venture,
)
from atlas.models.income import Opportunity
from atlas.models.mail import EmailDraft, EmailMessage

__all__ = [
    "JobRun",
    "ScheduledJob",
    "Approval",
    "AuditEvent",
    "Conversation",
    "MemoryItem",
    "Message",
    "Notification",
    "Task",
]
