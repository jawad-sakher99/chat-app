"""Admin-only API. Every route checks the role on the server (require_role).

For now: teams + invite codes, so sign-up can be used. The Admin page (Phase 4) adds more.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import channels
from app.database import get_db
from app.deps import require_role
from app.models import ORGANIZER_CODE_KEY, TIERS, AppSetting, Team
from app.security import new_invite_code

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_role("admin"))])


class TeamCreate(BaseModel):
    name: str = Field(min_length=1, max_length=50)  # also the team group's name (max 50)
    number: int = Field(ge=0, le=9999)
    tier: str = Field(pattern=f"^({'|'.join(TIERS)})$")


class TeamOut(BaseModel):
    id: int
    name: str
    number: int
    tier: str
    invite_code: str

    model_config = {"from_attributes": True}


@router.get("/teams", response_model=list[TeamOut])
def list_teams(db: Session = Depends(get_db)):
    return db.scalars(select(Team).order_by(Team.number)).all()


@router.post("/teams", response_model=TeamOut, status_code=status.HTTP_201_CREATED)
def create_team(body: TeamCreate, db: Session = Depends(get_db)):
    team = Team(name=body.name.strip(), number=body.number, tier=body.tier, invite_code=new_invite_code())
    db.add(team)
    try:
        db.flush()  # get team.id (and hit the unique name/number check) before the chat
        channels.create_team_chat(db, team)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "A team with this name or number exists")
    return team


@router.get("/organizer-code")
def organizer_code(db: Session = Depends(get_db)):
    row = db.get(AppSetting, ORGANIZER_CODE_KEY)
    if row is None:
        row = AppSetting(key=ORGANIZER_CODE_KEY, value=new_invite_code())
        db.add(row)
        db.commit()
    return {"invite_code": row.value}
