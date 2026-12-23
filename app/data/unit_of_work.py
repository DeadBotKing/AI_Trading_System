"""Transaction boundary shared by repositories and services."""

from types import TracebackType
from typing import Self

from sqlalchemy.orm import Session, sessionmaker

from app.data.checkpoint_store import PostgresCheckpointStore
from app.data.repositories import DurableJobRepository, MarketRepository, NewsRepository


class SqlAlchemyUnitOfWork:
    def __init__(self, factory: sessionmaker[Session]) -> None:
        self._factory = factory
        self.session: Session | None = None
        self.market: MarketRepository
        self.news: NewsRepository
        self.jobs: DurableJobRepository
        self.checkpoints: PostgresCheckpointStore

    def __enter__(self) -> Self:
        self.session = self._factory()
        self.market = MarketRepository(self.session)
        self.news = NewsRepository(self.session)
        self.jobs = DurableJobRepository(self.session)
        self.checkpoints = PostgresCheckpointStore(self.session)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self.session is None:
            return
        try:
            if exc_type is None:
                self.session.commit()
            else:
                self.session.rollback()
        finally:
            self.session.close()
            self.session = None
