"""Dotrix Swarm domain: public board coordination and sleep/wake workers on `fx acp`."""
from .board import (
    MAX_SWARM_MEMBERS,
    detect_stall,
    extract_swarm_goal,
    is_swarm_trigger,
    parse_mentions,
    resolve_wakeup_targets,
    validate_member_name,
)
from .models import SwarmMember, SwarmMessage, SwarmSession
from .runtime import SwarmRefused, SwarmRuntimeCoordinator
from .schemas import SwarmMemberRead, SwarmMessageRead, SwarmStateRead
from .service import SwarmService
from .workspaces import SwarmSliceWorkspaceAdapter

__all__ = [
    "MAX_SWARM_MEMBERS",
    "SwarmMember",
    "SwarmMemberRead",
    "SwarmMessage",
    "SwarmMessageRead",
    "SwarmRefused",
    "SwarmRuntimeCoordinator",
    "SwarmSession",
    "SwarmService",
    "SwarmSliceWorkspaceAdapter",
    "SwarmStateRead",
    "detect_stall",
    "extract_swarm_goal",
    "is_swarm_trigger",
    "parse_mentions",
    "resolve_wakeup_targets",
    "validate_member_name",
]
