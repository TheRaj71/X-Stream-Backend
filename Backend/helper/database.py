from datetime import datetime
from re import escape
from typing import Dict, List, Optional, Tuple, Union
from bson import ObjectId
from fastapi import HTTPException
import motor.motor_asyncio
from pydantic import ValidationError
from pymongo import ASCENDING, DESCENDING

from Backend.logger import LOGGER
from Backend.config import Telegram
from Backend.helper.encrypt import encode_string
from Backend.helper.modal import Episode, EpisodePack, MovieSchema, QualityDetail, Season, TVShowSchema

METADATA_REFRESH_FIELDS = (
    "languages",
    "rip",
    "rating",
    "vote_count",
    "popularity",
    "trailer_url",
    "cast",
    "watch_providers",
    "original_language",
    "origin_country",
    "production_countries",
    "content_tags",
)


class Database:
    def __init__(self, connection_uri: str = Telegram.DATABASE, db_name: str = "projectS"):
        self._conn = None
        self.db = None
        self.tv_collection = None
        self.movie_collection = None
        self.deploy_config = None
        self.connection_uri = connection_uri
        self.db_name = db_name

    async def connect(self):
        """Establish a connection to the database."""
        try:
            if self._conn is not None:
                self._conn.close()

            self._conn = motor.motor_asyncio.AsyncIOMotorClient(self.connection_uri)
            self.db = self._conn[self.db_name]

            # Ensure collections are assigned
            self.tv_collection = self.db["tv"]
            self.movie_collection = self.db["movie"]
            self.deploy_config = self.db["deploy_config"]
            self.trending_collection = self.db["trending"]

            LOGGER.info("Database connection established")

            # Debug: Print available collections
           # collections = await self.db.list_collection_names()
           # LOGGER.info(f"Available collections: {collections}")

        except Exception as e:
            LOGGER.error(f"Error connecting to the database: {e}")
            self._conn = None
            self.db = None


    async def disconnect(self):
        """Close the database connection."""
        if self._conn is not None:
            self._conn.close()
            LOGGER.info("Database connection closed")
        self._conn = None
        self.db = None
        self.tv_collection = None
        self.movie_collection = None
        self.trending_collection = None

    @staticmethod
    def _convert_object_id(document: dict) -> dict:
        """Convert MongoDB ObjectId to string."""
        if "_id" in document:
            document["_id"] = str(document["_id"])
        return document


    async def update_tv_show(self, tv_show_data: TVShowSchema) -> Optional[ObjectId]:
        try:
            tv_show_dict = tv_show_data.dict()
        except ValidationError as e:
            LOGGER.error(f"Validation error: {e}")
            return None

        existing_media = await self.tv_collection.find_one({
            "$or": [
                {"tmdb_id": tv_show_dict["tmdb_id"]},
                {"title": tv_show_dict["title"], "release_year": tv_show_dict["release_year"]}
            ]
        })

        if not existing_media:
            result = await self.tv_collection.insert_one(tv_show_dict)
            return result.inserted_id

        updated = False
        for season in tv_show_dict["seasons"]:
            season.setdefault("episodes", [])
            season.setdefault("packs", [])
            existing_season = next(
                (s for s in existing_media["seasons"]
                 if s["season_number"] == season["season_number"]), None)

            if existing_season:
                existing_season.setdefault("episodes", [])
                existing_season.setdefault("packs", [])
                for episode in season["episodes"]:
                    existing_episode = next(
                        (e for e in existing_season["episodes"]
                         if e["episode_number"] == episode["episode_number"]), None)

                    if existing_episode:
                        for quality in episode["telegram"]:
                            existing_quality = next(
                                (q for q in existing_episode["telegram"]
                                 if q["quality"] == quality["quality"]), None)

                            if existing_quality:
                                existing_quality.update(quality)
                                updated = True
                            else:
                                existing_episode["telegram"].append(quality)
                                updated = True
                    else:
                        existing_season["episodes"].append(episode)
                        updated = True

                for pack in season.get("packs", []):
                    existing_pack = next(
                        (p for p in existing_season["packs"]
                         if p["pack_id"] == pack["pack_id"]), None)

                    if existing_pack:
                        existing_pack.update({
                            "kind": pack.get("kind", existing_pack.get("kind")),
                            "title": pack.get("title", existing_pack.get("title")),
                            "episode_start": pack.get("episode_start", existing_pack.get("episode_start")),
                            "episode_end": pack.get("episode_end", existing_pack.get("episode_end")),
                            "episode_numbers": pack.get("episode_numbers", existing_pack.get("episode_numbers", [])),
                            "episodes": pack.get("episodes", existing_pack.get("episodes", [])),
                            "backdrop": pack.get("backdrop", existing_pack.get("backdrop", "")),
                        })
                        existing_pack.setdefault("telegram", [])
                        for quality in pack.get("telegram") or []:
                            existing_quality = next(
                                (q for q in existing_pack["telegram"]
                                 if q["quality"] == quality["quality"]), None)

                            if existing_quality:
                                existing_quality.update(quality)
                            else:
                                existing_pack["telegram"].append(quality)
                            updated = True
                    else:
                        existing_season["packs"].append(pack)
                        updated = True
            else:
                existing_media["seasons"].append(season)
                updated = True

        for field in METADATA_REFRESH_FIELDS:
            incoming_value = tv_show_dict.get(field)
            if incoming_value in (None, [], ""):
                continue
            if existing_media.get(field) != incoming_value:
                existing_media[field] = incoming_value
                updated = True

        if updated:
            existing_media["updated_on"] = datetime.utcnow()
            await self.tv_collection.replace_one(
                {"tmdb_id": tv_show_dict["tmdb_id"]}, existing_media)
            return existing_media["_id"]
        else:
            LOGGER.info(f"No updates made for: {tv_show_dict['tmdb_id']}")
            return existing_media["_id"]

    async def update_movie(self, movie_data: MovieSchema) -> Optional[ObjectId]:
        if self.movie_collection is None:
            LOGGER.error("Database collection is not initialized. Did you call db.connect()?")
            return None
        try:
            movie_dict = movie_data.dict()
        except ValidationError as e:
            LOGGER.error(f"Validation error: {e}")
            return None

        existing_media = await self.movie_collection.find_one({
            "$or": [
                {"tmdb_id": movie_dict["tmdb_id"]},
                {"title": movie_dict["title"], "release_year": movie_dict["release_year"]}
            ]
        })

        if not existing_media:
            result = await self.movie_collection.insert_one(movie_dict)
            return result.inserted_id

        updated = False
        for quality in movie_dict["telegram"]:
            existing_quality = next(
                (q for q in existing_media["telegram"]
                 if q["quality"] == quality["quality"]), None)

            if existing_quality:
                existing_quality.update(quality)
                updated = True
            else:
                existing_media["telegram"].append(quality)
                updated = True

        for field in METADATA_REFRESH_FIELDS:
            incoming_value = movie_dict.get(field)
            if incoming_value in (None, [], ""):
                continue
            if existing_media.get(field) != incoming_value:
                existing_media[field] = incoming_value
                updated = True

        if updated:
            existing_media["updated_on"] = datetime.utcnow()
            await self.movie_collection.replace_one(
                {"tmdb_id": movie_dict["tmdb_id"]}, existing_media)
            return existing_media["_id"]
        else:
            LOGGER.info(f"No updates made for: {movie_dict['tmdb_id']}")
            return existing_media["_id"]

    async def insert_media(
        self,
        metadata_info: dict,
        hash: str,
        channel: int,
        msg_id: int,
        size: str,
        name: str
    ) -> Optional[ObjectId]:
        data = {"chat_id": channel, "msg_id": msg_id, "hash": hash}
        encoded_string = await encode_string(data)

        if metadata_info['media_type'] == "movie":
            media = MovieSchema(
                tmdb_id=metadata_info['tmdb_id'],
                title=metadata_info['title'],
                genres=metadata_info['genres'],
                description=metadata_info['description'],
                rating=metadata_info['rate'],
                vote_count=metadata_info.get('vote_count', 0),
                popularity=metadata_info.get('popularity', 0),
                release_year=metadata_info['year'],
                poster=metadata_info['poster'],
                backdrop=metadata_info['backdrop'],
                trailer_url=metadata_info.get('trailer_url'),
                cast=metadata_info.get('cast', []),
                watch_providers=metadata_info.get('watch_providers', []),
                original_language=metadata_info.get('original_language'),
                origin_country=metadata_info.get('origin_country', []),
                production_countries=metadata_info.get('production_countries', []),
                content_tags=metadata_info.get('content_tags', []),
                runtime=metadata_info['runtime'],
                media_type=metadata_info['media_type'],
                languages=metadata_info['languages'],
                rip=metadata_info['rip'],
                telegram=[
                    QualityDetail(
                        quality=metadata_info['quality'],
                        id=encoded_string,
                        name=name,
                        size=size
                    )]
            )
            return await self.update_movie(media)
        else:
            telegram_quality = QualityDetail(
                quality=metadata_info['quality'],
                id=encoded_string,
                name=name,
                size=size
            )
            season_payload = Season(
                season_number=metadata_info['season_number'],
                episodes=[],
                packs=[]
            )

            if metadata_info.get("pack"):
                pack = metadata_info["pack"]
                season_payload.packs.append(
                    EpisodePack(
                        pack_id=pack["pack_id"],
                        kind=pack["kind"],
                        title=pack["title"],
                        episode_start=pack.get("episode_start"),
                        episode_end=pack.get("episode_end"),
                        episode_numbers=pack.get("episode_numbers", []),
                        episodes=pack.get("episodes", []),
                        backdrop=pack.get("backdrop", ""),
                        telegram=[telegram_quality]
                    )
                )
            else:
                season_payload.episodes.append(
                    Episode(
                        episode_number=metadata_info['episode_number'],
                        title=metadata_info['episode_title'],
                        episode_backdrop=metadata_info['episode_backdrop'],
                        telegram=[telegram_quality]
                    )
                )

            tv_show = TVShowSchema(
                tmdb_id=metadata_info['tmdb_id'],
                title=metadata_info['title'],
                genres=metadata_info['genres'],
                description=metadata_info['description'],
                rating=metadata_info['rate'],
                vote_count=metadata_info.get('vote_count', 0),
                popularity=metadata_info.get('popularity', 0),
                release_year=metadata_info['year'],
                poster=metadata_info['poster'],
                backdrop=metadata_info['backdrop'],
                trailer_url=metadata_info.get('trailer_url'),
                cast=metadata_info.get('cast', []),
                watch_providers=metadata_info.get('watch_providers', []),
                original_language=metadata_info.get('original_language'),
                origin_country=metadata_info.get('origin_country', []),
                production_countries=metadata_info.get('production_countries', []),
                content_tags=metadata_info.get('content_tags', []),
                media_type=metadata_info['media_type'],
                status=metadata_info['status'],
                total_seasons=metadata_info['total_seasons'],
                total_episodes=metadata_info['total_episodes'],
                languages=metadata_info['languages'],
                rip=metadata_info['rip'],
                seasons=[season_payload]
            )
            return await self.update_tv_show(tv_show)

    async def sort_tv_shows(
        self,
        sort_params: List[Tuple[str, str]],
        page: int,
        page_size: int,
        genres: Optional[List[str]] = None,
        genre_mode: str = "any",
        provider_id: Optional[int] = None,
        provider_name: Optional[str] = None,
    ) -> dict:
        skip = (page - 1) * page_size
        sort_criteria = [(field, ASCENDING if direction == "asc" else DESCENDING)
                        for field, direction in sort_params]
        match_filter = self._combine_filters(
            self._genre_filter(genres, genre_mode),
            self._provider_filter(provider_id=provider_id, provider_name=provider_name),
        )

        pipeline = [
            *([{"$match": match_filter}] if match_filter else []),
            {"$sort": dict(sort_criteria)},
            {"$facet": {
                "metadata": [{"$count": "total_count"}],
                "data": [{"$skip": skip}, {"$limit": page_size}]
            }}
        ]

        result = await self.tv_collection.aggregate(pipeline).to_list(1)
        total_count = result[0]["metadata"][0]["total_count"] if result[0]["metadata"] else 0
        sorted_shows = [TVShowSchema(**doc) for doc in result[0]["data"]]
        return {"total_count": total_count, "tv_shows": sorted_shows}

    async def sort_movies(
        self,
        sort_params: List[Tuple[str, str]],
        page: int,
        page_size: int,
        genres: Optional[List[str]] = None,
        genre_mode: str = "any",
        provider_id: Optional[int] = None,
        provider_name: Optional[str] = None,
    ) -> dict:
        skip = (page - 1) * page_size
        sort_criteria = [(field, ASCENDING if direction == "asc" else DESCENDING)
                        for field, direction in sort_params]
        match_filter = self._combine_filters(
            self._genre_filter(genres, genre_mode),
            self._provider_filter(provider_id=provider_id, provider_name=provider_name),
        )

        pipeline = [
            *([{"$match": match_filter}] if match_filter else []),
            {"$sort": dict(sort_criteria)},
            {"$facet": {
                "metadata": [{"$count": "total_count"}],
                "data": [{"$skip": skip}, {"$limit": page_size}]
            }}
        ]

        result = await self.movie_collection.aggregate(pipeline).to_list(1)
        total_count = result[0]["metadata"][0]["total_count"] if result[0]["metadata"] else 0
        sorted_movies = [MovieSchema(**doc) for doc in result[0]["data"]]
        return {"total_count": total_count, "movies": sorted_movies}

    async def get_mixed_collection(
        self,
        collection_type: str,
        page: int = 1,
        page_size: int = 20,
    ) -> dict:
        skip = (page - 1) * page_size
        fetch_limit = skip + page_size
        sort_criteria = [("release_year", DESCENDING), ("updated_on", DESCENDING), ("rating", DESCENDING)]

        if collection_type == "kdrama":
            query = self._korean_content_query()
        elif collection_type == "anime":
            query = self._anime_content_query()
        else:
            raise ValueError("collection_type must be 'kdrama' or 'anime'")

        movie_cursor = self.movie_collection.find(query).sort(sort_criteria).limit(fetch_limit)
        tv_cursor = self.tv_collection.find(query).sort(sort_criteria).limit(fetch_limit)
        movie_results = [self._convert_object_id(doc) for doc in await movie_cursor.to_list(fetch_limit)]
        tv_results = [self._convert_object_id(doc) for doc in await tv_cursor.to_list(fetch_limit)]

        combined = sorted(
            movie_results + tv_results,
            key=lambda item: (
                item.get("release_year") or 0,
                item.get("updated_on") or datetime.min,
                item.get("rating") or 0,
            ),
            reverse=True,
        )
        total_count = await self.movie_collection.count_documents(query) + await self.tv_collection.count_documents(query)
        return {
            "total_count": total_count,
            "results": combined[skip:skip + page_size],
        }

    async def get_editors_choice(
        self,
        media_type: str = "all",
        page: int = 1,
        page_size: int = 20,
        min_rating: float = 7.0,
        min_files: int = 1,
    ) -> dict:
        skip = (page - 1) * page_size

        movie_pipeline = self._editors_choice_pipeline(
            media_type="movie",
            min_rating=min_rating,
            min_files=min_files,
        )
        tv_pipeline = self._editors_choice_pipeline(
            media_type="tv",
            min_rating=min_rating,
            min_files=min_files,
        )

        if media_type == "movie":
            collection, pipeline = self.movie_collection, movie_pipeline
            result_key = "movies"
        elif media_type in ("tv", "tvshow"):
            collection, pipeline = self.tv_collection, tv_pipeline
            result_key = "tv_shows"
        else:
            movie_results, tv_results = await self._get_mixed_editors_choice(
                movie_pipeline,
                tv_pipeline,
            )
            combined = sorted(
                movie_results + tv_results,
                key=lambda item: (
                    item.get("editor_score", 0),
                    item.get("rating", 0),
                    item.get("updated_on") or datetime.min,
                ),
                reverse=True,
            )
            return {
                "total_count": len(combined),
                "results": [self._convert_object_id(doc) for doc in combined[skip:skip + page_size]],
            }

        result = await collection.aggregate([
            *pipeline,
            {"$facet": {
                "metadata": [{"$count": "total_count"}],
                "data": [{"$skip": skip}, {"$limit": page_size}],
            }},
        ]).to_list(1)
        total_count = result[0]["metadata"][0]["total_count"] if result[0]["metadata"] else 0
        return {
            "total_count": total_count,
            result_key: [self._convert_object_id(doc) for doc in result[0]["data"]],
        }

    async def _get_mixed_editors_choice(self, movie_pipeline: list, tv_pipeline: list) -> Tuple[List[dict], List[dict]]:
        movie_results = await self.movie_collection.aggregate(movie_pipeline).to_list(None)
        tv_results = await self.tv_collection.aggregate(tv_pipeline).to_list(None)
        return movie_results, tv_results

    def _genre_filter(self, genres: Optional[List[str]], genre_mode: str = "any") -> dict:
        clean_genres = [genre.strip() for genre in genres or [] if genre and genre.strip()]
        if not clean_genres:
            return {}

        if genre_mode == "all":
            return {"genres": {"$all": clean_genres}}
        return {"genres": {"$in": clean_genres}}

    def _combine_filters(self, *filters: dict) -> dict:
        active = [item for item in filters if item]
        if not active:
            return {}
        if len(active) == 1:
            return active[0]
        return {"$and": active}

    def _provider_filter(
        self,
        provider_id: Optional[int] = None,
        provider_ids: Optional[List[int]] = None,
        provider_name: Optional[str] = None,
    ) -> dict:
        conditions = []
        ids = []
        if provider_id is not None:
            ids.append(int(provider_id))
        for item in provider_ids or []:
            if item is not None and int(item) not in ids:
                ids.append(int(item))
        if ids:
            if len(ids) == 1:
                conditions.append({"watch_providers.provider_id": ids[0]})
            else:
                conditions.append({"watch_providers.provider_id": {"$in": ids}})
        if provider_name and provider_name.strip():
            conditions.append({
                "watch_providers.name": {"$regex": escape(provider_name.strip()), "$options": "i"}
            })
        if not conditions:
            return {}
        if len(conditions) == 1:
            return conditions[0]
        return {"$or": conditions}

    async def get_providers(self, media_type: str = "all", limit: int = 24) -> dict:
        pipeline = [
            {"$match": {"watch_providers.0": {"$exists": True}}},
            {"$project": {"tmdb_id": 1, "watch_providers": 1}},
            {"$unwind": "$watch_providers"},
            {"$match": {"watch_providers.provider_id": {"$ne": None}}},
            {"$group": {
                "_id": {
                    "provider_id": "$watch_providers.provider_id",
                    "tmdb_id": "$tmdb_id",
                },
                "name": {"$first": "$watch_providers.name"},
                "logo": {"$first": "$watch_providers.logo"},
            }},
            {"$group": {
                "_id": "$_id.provider_id",
                "name": {"$first": "$name"},
                "logo": {"$first": "$logo"},
                "count": {"$sum": 1},
            }},
        ]

        merged: Dict[int, dict] = {}
        collections = []
        if media_type in ("all", "movie"):
            collections.append(("movie", self.movie_collection))
        if media_type in ("all", "tv", "tvshow"):
            collections.append(("tv", self.tv_collection))

        for kind, collection in collections:
            if collection is None:
                continue
            rows = await collection.aggregate(pipeline).to_list(None)
            for row in rows:
                pid = int(row["_id"])
                entry = merged.setdefault(pid, {
                    "provider_id": pid,
                    "name": row.get("name") or "",
                    "logo": row.get("logo") or "",
                    "movie_count": 0,
                    "tv_count": 0,
                    "count": 0,
                })
                if not entry["name"] and row.get("name"):
                    entry["name"] = row["name"]
                if not entry["logo"] and row.get("logo"):
                    entry["logo"] = row["logo"]
                row_count = int(row.get("count") or 0)
                if kind == "movie":
                    entry["movie_count"] += row_count
                else:
                    entry["tv_count"] += row_count
                entry["count"] = entry["movie_count"] + entry["tv_count"]

        providers = sorted(
            merged.values(),
            key=lambda item: (-item["count"], item["name"].lower()),
        )
        return {
            "total_count": len(providers),
            "providers": providers[:max(limit, 1)],
        }

    async def get_by_provider(
        self,
        provider_id: Optional[int] = None,
        provider_ids: Optional[List[int]] = None,
        provider_name: Optional[str] = None,
        media_type: str = "all",
        page: int = 1,
        page_size: int = 20,
        sort_by: str = "updated_on:desc",
    ) -> dict:
        query = self._provider_filter(
            provider_id=provider_id,
            provider_ids=provider_ids,
            provider_name=provider_name,
        )
        if not query:
            return {"total_count": 0, "results": [], "provider": None}

        if ":" in sort_by:
            sort_field, sort_dir = sort_by.split(":", 1)
        else:
            sort_field, sort_dir = sort_by, "desc"
        allowed_fields = {"updated_on", "rating", "release_year", "popularity", "title"}
        if sort_field not in allowed_fields:
            sort_field = "updated_on"
        reverse = sort_dir.lower() != "asc"
        mongo_dir = DESCENDING if reverse else ASCENDING

        skip = (page - 1) * page_size
        fetch_limit = skip + page_size

        projection = {
            "_id": 1,
            "tmdb_id": 1,
            "title": 1,
            "genres": 1,
            "description": 1,
            "rating": 1,
            "popularity": 1,
            "release_year": 1,
            "poster": 1,
            "backdrop": 1,
            "trailer_url": 1,
            "media_type": 1,
            "updated_on": 1,
            "total_seasons": 1,
            "total_episodes": 1,
            "runtime": 1,
            "languages": 1,
            "rip": 1,
            "watch_providers": 1,
        }

        combined: List[dict] = []
        total_count = 0
        targets = []
        if media_type in ("all", "movie"):
            targets.append(self.movie_collection)
        if media_type in ("all", "tv", "tvshow"):
            targets.append(self.tv_collection)

        for collection in targets:
            if collection is None:
                continue
            cursor = collection.find(query, projection).sort([(sort_field, mongo_dir), ("rating", DESCENDING)]).limit(fetch_limit)
            docs = [self._convert_object_id(doc) for doc in await cursor.to_list(fetch_limit)]
            combined.extend(docs)
            total_count += await collection.count_documents(query)

        def sort_key(item: dict):
            if sort_field == "title":
                return (str(item.get("title") or "").lower(), float(item.get("rating") or 0))
            if sort_field == "updated_on":
                return (item.get("updated_on") or datetime.min, float(item.get("rating") or 0))
            return (float(item.get(sort_field) or 0), item.get("updated_on") or datetime.min)

        combined.sort(key=sort_key, reverse=reverse)

        provider_info = None
        target_ids = set(provider_ids or [])
        if provider_id is not None:
            target_ids.add(int(provider_id))
        for doc in combined:
            for wp in doc.get("watch_providers") or []:
                wp_id = wp.get("provider_id")
                wp_name = wp.get("name") or ""
                id_match = wp_id is not None and int(wp_id) in target_ids
                name_match = bool(provider_name and provider_name.strip().lower() in wp_name.lower())
                if id_match or name_match:
                    provider_info = {
                        "provider_id": wp_id,
                        "name": wp_name,
                        "logo": wp.get("logo") or "",
                    }
                    break
            if provider_info:
                break

        return {
            "total_count": total_count,
            "provider": provider_info,
            "results": combined[skip:skip + page_size],
        }

    def _exact_text_regex(self, value: str) -> dict:
        return {"$regex": f"^{escape(value)}$", "$options": "i"}

    def _korean_content_query(self) -> dict:
        missing_tags = {"$or": [{"content_tags": {"$exists": False}}, {"content_tags": []}]}
        return {
            "$or": [
                {"content_tags": self._exact_text_regex("kdrama")},
                {"content_tags": self._exact_text_regex("korean")},
                {"origin_country": self._exact_text_regex("KR")},
                {"production_countries": self._exact_text_regex("KR")},
                {"original_language": self._exact_text_regex("ko")},
                {"$and": [missing_tags, {"languages": self._exact_text_regex("ko")}]},
                {"$and": [missing_tags, {"languages": self._exact_text_regex("Korean")}]},
            ]
        }

    def _anime_content_query(self) -> dict:
        missing_tags = {"$or": [{"content_tags": {"$exists": False}}, {"content_tags": []}]}
        return {
            "$or": [
                {"content_tags": self._exact_text_regex("anime")},
                {
                    "$and": [
                        {"genres": self._exact_text_regex("Animation")},
                        {
                            "$or": [
                                {"origin_country": {"$in": ["JP", "KR", "CN", "TW"]}},
                                {"production_countries": {"$in": ["JP", "KR", "CN", "TW"]}},
                                {"original_language": {"$in": ["ja", "ko", "zh", "cn"]}},
                            ]
                        },
                    ]
                },
                {"$and": [missing_tags, {"genres": self._exact_text_regex("Animation")}]},
            ]
        }

    def _editors_choice_pipeline(
        self,
        media_type: str,
        min_rating: float,
        min_files: int,
    ) -> list:
        if media_type == "movie":
            available_files_expression = {"$size": {"$ifNull": ["$telegram", []]}}
        else:
            available_files_expression = {
                "$sum": {
                    "$map": {
                        "input": {"$ifNull": ["$seasons", []]},
                        "as": "season",
                        "in": {
                            "$add": [
                                {
                                    "$sum": {
                                        "$map": {
                                            "input": {"$ifNull": ["$$season.episodes", []]},
                                            "as": "episode",
                                            "in": {"$size": {"$ifNull": ["$$episode.telegram", []]}},
                                        }
                                    }
                                },
                                {
                                    "$sum": {
                                        "$map": {
                                            "input": {"$ifNull": ["$$season.packs", []]},
                                            "as": "pack",
                                            "in": {"$size": {"$ifNull": ["$$pack.telegram", []]}},
                                        }
                                    }
                                }
                            ]
                        },
                    }
                }
            }
        match_filter = {
            "rating": {"$gte": min_rating},
            "available_files": {"$gte": min_files},
        }

        return [
            {"$addFields": {
                "available_files": available_files_expression,
                "vote_count_safe": {"$ifNull": ["$vote_count", 0]},
                "popularity_safe": {"$ifNull": ["$popularity", 0]},
            }},
            {"$match": match_filter},
            {"$addFields": {
                "editor_score": {
                    "$add": [
                        {"$multiply": ["$rating", 10]},
                        {"$min": ["$available_files", 10]},
                        {"$divide": ["$vote_count_safe", 1000]},
                        {"$divide": ["$popularity_safe", 10]},
                    ]
                }
            }},
            {"$project": {
                "_id": 1,
                "tmdb_id": 1,
                "title": 1,
                "genres": 1,
                "description": 1,
                "rating": 1,
                "release_year": 1,
                "poster": 1,
                "backdrop": 1,
                "trailer_url": 1,
                "cast": 1,
                "watch_providers": 1,
                "media_type": 1,
                "updated_on": 1,
                "available_files": 1,
                "editor_score": 1,
                "vote_count": "$vote_count_safe",
                "popularity": "$popularity_safe",
                "total_seasons": 1,
                "total_episodes": 1,
                "runtime": 1,
                "languages": 1,
                "rip": 1,
            }},
            {"$sort": {
                "editor_score": -1,
                "rating": -1,
                "available_files": -1,
                "updated_on": -1,
            }},
        ]

    async def get_media_summary(self, media_type: str, tmdb_id: int) -> Optional[dict]:
        collection = self.movie_collection if media_type == "movie" else self.tv_collection
        document = await collection.find_one(
            {"tmdb_id": tmdb_id},
            {
                "_id": 1,
                "tmdb_id": 1,
                "title": 1,
                "genres": 1,
                "description": 1,
                "rating": 1,
                "release_year": 1,
                "poster": 1,
                "backdrop": 1,
                "trailer_url": 1,
                "cast": 1,
                "watch_providers": 1,
                "media_type": 1,
                "updated_on": 1,
                "total_seasons": 1,
                "total_episodes": 1,
                "runtime": 1,
                "languages": 1,
                "rip": 1,
            },
        )
        return self._convert_object_id(document) if document else None

    async def pin_trending(
        self,
        media_type: str,
        tmdb_id: int,
        slot: Optional[int] = None,
    ) -> dict:
        media_type = "movie" if media_type in ("movie", "mov") else "tv"
        media = await self.get_media_summary(media_type, tmdb_id)
        if not media:
            raise HTTPException(status_code=404, detail="Media not found")

        if slot is None:
            used_slots = await self.trending_collection.distinct("slot")
            slot = next((item for item in range(1, 11) if item not in used_slots), None)
            if slot is None:
                oldest_pin = await self.trending_collection.find_one({}, sort=[("pinned_on", ASCENDING)])
                if not oldest_pin:
                    slot = 1
                else:
                    slot = oldest_pin["slot"]
                    await self.trending_collection.delete_one({"_id": oldest_pin["_id"]})

        if slot < 1 or slot > 10:
            raise HTTPException(status_code=400, detail="Trending slot must be between 1 and 10")

        await self.trending_collection.delete_many({
            "media_type": media_type,
            "tmdb_id": tmdb_id,
        })
        await self.trending_collection.update_one(
            {"slot": slot},
            {"$set": {
                "slot": slot,
                "media_type": media_type,
                "tmdb_id": tmdb_id,
                "pinned_on": datetime.utcnow(),
            }},
            upsert=True,
        )
        return {"slot": slot, "media": media}

    async def unpin_trending(self, slot: int) -> bool:
        result = await self.trending_collection.delete_one({"slot": slot})
        return result.deleted_count > 0

    async def move_trending(self, from_slot: int, to_slot: int) -> bool:
        if from_slot < 1 or from_slot > 10 or to_slot < 1 or to_slot > 10:
            raise HTTPException(status_code=400, detail="Trending slots must be between 1 and 10")

        source = await self.trending_collection.find_one({"slot": from_slot})
        if not source:
            return False

        target = await self.trending_collection.find_one({"slot": to_slot})
        if target:
            await self.trending_collection.update_one({"_id": target["_id"]}, {"$set": {"slot": from_slot}})
        await self.trending_collection.update_one({"_id": source["_id"]}, {"$set": {"slot": to_slot}})
        return True

    async def get_trending(self) -> dict:
        pins = await self.trending_collection.find({}).sort("slot", ASCENDING).to_list(10)
        results = []
        stale_slots = []

        for pin in pins:
            media = await self.get_media_summary(pin.get("media_type"), pin.get("tmdb_id"))
            if not media:
                stale_slots.append(pin["slot"])
                continue
            media["trending_slot"] = pin["slot"]
            media["pinned_on"] = pin.get("pinned_on")
            results.append(media)

        if stale_slots:
            await self.trending_collection.delete_many({"slot": {"$in": stale_slots}})

        return {"total_count": len(results), "results": results}

    async def find_similar_media(
        self,
        tmdb_id: int,
        media_type: str,
        page: int = 1,
        page_size: int = 10
    ) -> dict:
        collection = self.movie_collection if media_type == "movie" else self.tv_collection
        parent_media = await collection.find_one({"tmdb_id": tmdb_id})

        if not parent_media:
            raise HTTPException(status_code=404, detail="Media not found")

        parent_genres = parent_media.get("genres", [])
        if not parent_genres:
            return {"total_count": 0, "similar_media": []}

        skip = (page - 1) * page_size
        pipeline = [
            {"$match": {
                "tmdb_id": {"$ne": tmdb_id},
                "genres": {"$in": parent_genres}
            }},
            {"$addFields": {
                "genreMatchCount": {"$size": {"$setIntersection": ["$genres", parent_genres]}}
            }},
            {"$sort": {"genreMatchCount": -1, "rating": -1}},
            {"$facet": {
                "metadata": [{"$count": "total_count"}],
                "data": [{"$skip": skip}, {"$limit": page_size}]
            }}
        ]

        result = await collection.aggregate(pipeline).to_list(1)
        total_count = result[0]["metadata"][0]["total_count"] if result[0]["metadata"] else 0
        similar_media = [self._convert_object_id(doc) for doc in result[0]["data"]]
        return {"total_count": total_count, "similar_media": similar_media}

    async def search_documents(
        self,
        query: str,
        page: int,
        page_size: int
    ) -> dict:
        skip = (page - 1) * page_size
        words = query.split()
        regex_query = {'$regex': '.*' + '.*'.join(words) + '.*', '$options': 'i'}

        tv_pipeline = [
            {"$match": {"$or": [
                {"title": regex_query},
                {"seasons.episodes.telegram.name": regex_query},
                {"seasons.packs.telegram.name": regex_query},
                {"seasons.packs.title": regex_query},
            ]}},
            {"$project": {
                "_id": 1, "tmdb_id": 1, "title": 1, "genres": 1, "rating": 1,
                "release_year": 1, "poster": 1, "backdrop": 1, "description": 1,
                "total_seasons": 1, "total_episodes": 1, "media_type": 1
            }}
        ]

        movie_pipeline = [
            {"$match": {"$or": [
                {"title": regex_query},
                {"telegram.name": regex_query}
            ]}},
            {"$project": {
                "_id": 1, "tmdb_id": 1, "title": 1, "genres": 1, "rating": 1,
                "release_year": 1, "poster": 1, "backdrop": 1, "description": 1,
                "media_type": 1
            }}
        ]

        tv_results = await self.tv_collection.aggregate(tv_pipeline).to_list(None)
        movie_results = await self.movie_collection.aggregate(movie_pipeline).to_list(None)
        combined = tv_results + movie_results

        return {
            "total_count": len(combined),
            "results": [self._convert_object_id(doc) for doc in combined[skip:skip+page_size]]
        }

    async def get_media_details(
        self,
        tmdb_id: int,
        season_number: Optional[int] = None,
        episode_number: Optional[int] = None
    ) -> Optional[dict]:
        if episode_number is not None and season_number is not None:
            tv_show = await self.tv_collection.find_one({"tmdb_id": tmdb_id})
            if not tv_show:
                return None
            for season in tv_show.get("seasons", []):
                if season.get("season_number") == season_number:
                    for episode in season.get("episodes", []):
                        if episode.get("episode_number") == episode_number:
                            details = self._convert_object_id(episode)
                            details.update({
                                "tmdb_id": tmdb_id,
                                "type": "tv",
                                "season_number": season_number,
                                "episode_number": episode_number,
                                "backdrop": episode.get("episode_backdrop")
                            })
                            return details
            return None

        elif season_number is not None:
            tv_show = await self.tv_collection.find_one({"tmdb_id": tmdb_id})
            if not tv_show:
                return None
            for season in tv_show.get("seasons", []):
                if season.get("season_number") == season_number:
                    season["episodes"] = sorted(
                        season.get("episodes", []),
                        key=lambda episode: episode.get("episode_number", 0),
                    )
                    season["packs"] = sorted(
                        season.get("packs", []),
                        key=lambda pack: (
                            pack.get("episode_start") is None,
                            pack.get("episode_start") or 0,
                            pack.get("episode_end") or 0,
                            pack.get("pack_id", ""),
                        ),
                    )
                    details = self._convert_object_id(season)
                    details.update({
                        "tmdb_id": tmdb_id,
                        "type": "tv",
                        "season_number": season_number
                    })
                    return details
            return None

        else:
            tv_doc = await self.tv_collection.find_one({"tmdb_id": tmdb_id})
            if tv_doc:
                tv_doc = self._convert_object_id(tv_doc)
                tv_doc["type"] = "tv"
                return tv_doc

            movie_doc = await self.movie_collection.find_one({"tmdb_id": tmdb_id})
            if movie_doc:
                movie_doc = self._convert_object_id(movie_doc)
                movie_doc["type"] = "movie"
                return movie_doc

            return None

    async def get_quality_details(
        self,
        tmdb_id: int,
        quality: str,
        season: Optional[int] = None,
        episode: Optional[int] = None
    ) -> List[Dict[str, int]]:
        if season is None:
            # Movie case
            doc = await self.movie_collection.find_one(
                {"tmdb_id": tmdb_id},
                {"telegram": 1}
            )
            if not doc:
                return []
            return [
                {"id": item["id"], "name": item["name"]}
                for item in doc.get("telegram", [])
                if item["quality"] == quality
            ]
        else:
            # TV show case
            doc = await self.tv_collection.find_one(
                {"tmdb_id": tmdb_id},
                {"seasons": 1}
            )
            if not doc:
                return []

            results = []
            for s in doc.get("seasons", []):
                if s["season_number"] == season:
                    episodes = s.get("episodes", [])

                    # Filter by specific episode if provided
                    if episode is not None:
                        episodes = [ep for ep in episodes if ep["episode_number"] == episode]

                    for ep in episodes:
                        results.extend([
                            {"id": t["id"], "name": t["name"]}
                            for t in ep.get("telegram", [])
                            if t["quality"] == quality
                        ])
            return results


    async def delete_document(
        self,
        media_type: str,
        tmdb_id: int
    ) -> bool:
        if media_type == "mov":
            result = await self.movie_collection.delete_one({"tmdb_id": tmdb_id})
        else:
            result = await self.tv_collection.delete_one({"tmdb_id": tmdb_id})

        if result.deleted_count > 0:
            await self.trending_collection.delete_many({
                "media_type": "movie" if media_type == "mov" else "tv",
                "tmdb_id": tmdb_id,
            })
            LOGGER.info(f"{media_type} with tmdb_id {tmdb_id} deleted successfully.")
            return True
        LOGGER.info(f"No document found with tmdb_id {tmdb_id}.")
        return False
