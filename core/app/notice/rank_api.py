"""Internal, non-provider ranking over an authorized bounded source page."""
from pydantic import Field, model_validator
from app.schemas.notice import NoticeModel
from app.schemas.dialogue import ConfirmedPreferences
from app.notice.crawler_adapter import CrawlerNoticeProjection, adapt_crawler_notice
from app.notice.metadata import MetadataScope
from app.notice.retrieval import rank_for_recommendation


class RankRequest(NoticeModel):
    confirmed_preferences: ConfirmedPreferences
    selected_site_ids: tuple[str, ...] = Field(max_length=100)
    notices: tuple[CrawlerNoticeProjection, ...] = Field(max_length=30)

    @model_validator(mode="after")
    def scope(self):
        if self.selected_site_ids:
            MetadataScope(board_ids=self.selected_site_ids)
        if len({n.notice_id for n in self.notices}) != len(self.notices):
            raise ValueError("duplicate_notice")
        if any(n.site_id not in self.selected_site_ids for n in self.notices):
            raise ValueError("out_of_scope")
        return self


class RankResponse(NoticeModel):
    notice_ids: tuple[str, ...]
    positive_count: int


def rank_page(request: RankRequest) -> RankResponse:
    notices = tuple(adapt_crawler_notice(row).notice for row in request.notices)
    ranked = rank_for_recommendation(notices, request.confirmed_preferences)
    return RankResponse(notice_ids=tuple(n.notice_id for n in ranked.notices),
                        positive_count=ranked.positive_count)
