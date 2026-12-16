-- AI PPT Generator 数据库结构快照（仅结构，不含数据）
--
-- 生成方式：pg_dump -U aippt -d aippt --schema-only --no-owner --no-privileges
-- 对应 Alembic 版本：f1a2b3c4d5e6
--   （backend/alembic/versions/f1a2b3c4d5e6_add_admin_and_usage_stats.py）
-- 生成日期：2026-12-16
--
-- 注意：本文件仅供查阅和归档，不是建库的唯一来源。
-- 项目通过 Alembic 迁移维护表结构：cd backend && alembic upgrade head
-- 修改字段请新增迁移脚本，并同步更新 backend/app/models 下的 ORM 实体。
--

--
-- PostgreSQL database dump
--

\restrict SrEabIjQVfEpGxSHfFtY5XF1nAWYojd8IsV6mVuiyaesLO8QXrU1hdkTQm1FiLj

-- Dumped from database version 16.16
-- Dumped by pg_dump version 16.16

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: alembic_version; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);


--
-- Name: project_outlines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.project_outlines (
    id uuid NOT NULL,
    project_id uuid NOT NULL,
    status character varying(16) NOT NULL,
    pages jsonb NOT NULL,
    revision integer NOT NULL,
    job_id character varying(100),
    error text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    input_signature character varying(64)
);


--
-- Name: project_sources; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.project_sources (
    id uuid NOT NULL,
    project_id uuid NOT NULL,
    kind character varying(16) NOT NULL,
    filename character varying(255),
    content_type character varying(128),
    size_bytes integer,
    storage_key character varying(512),
    sections jsonb NOT NULL,
    warnings jsonb NOT NULL,
    char_count integer NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: projects; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.projects (
    id uuid NOT NULL,
    user_id uuid NOT NULL,
    title character varying(200) NOT NULL,
    audience character varying(100),
    tone character varying(32) NOT NULL,
    page_count integer NOT NULL,
    theme_id character varying(50) NOT NULL,
    status character varying(32) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    theme_overrides jsonb DEFAULT '{}'::jsonb NOT NULL,
    layout_mode character varying(16) DEFAULT 'flex'::character varying NOT NULL,
    content_density character varying(16) DEFAULT 'medium'::character varying NOT NULL
);


--
-- Name: slides; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.slides (
    id uuid NOT NULL,
    project_id uuid NOT NULL,
    outline_page_id uuid NOT NULL,
    "position" integer NOT NULL,
    layout_id character varying(50) NOT NULL,
    title character varying(200) NOT NULL,
    status character varying(16) NOT NULL,
    blocks jsonb NOT NULL,
    speaker_notes text,
    issues jsonb NOT NULL,
    error text,
    revision integer NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    layout_mode character varying(16) DEFAULT 'flex'::character varying NOT NULL,
    layout_tree jsonb
);


--
-- Name: usage_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.usage_events (
    id uuid NOT NULL,
    type character varying(32) NOT NULL,
    visitor_id character varying(64),
    user_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: users; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.users (
    id uuid NOT NULL,
    email character varying(320) NOT NULL,
    password_hash character varying(255) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    is_admin boolean DEFAULT false NOT NULL
);


--
-- Name: alembic_version alembic_version_pkc; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);


--
-- Name: project_outlines project_outlines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.project_outlines
    ADD CONSTRAINT project_outlines_pkey PRIMARY KEY (id);


--
-- Name: project_sources project_sources_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.project_sources
    ADD CONSTRAINT project_sources_pkey PRIMARY KEY (id);


--
-- Name: projects projects_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.projects
    ADD CONSTRAINT projects_pkey PRIMARY KEY (id);


--
-- Name: slides slides_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.slides
    ADD CONSTRAINT slides_pkey PRIMARY KEY (id);


--
-- Name: project_outlines uq_project_outlines_project_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.project_outlines
    ADD CONSTRAINT uq_project_outlines_project_id UNIQUE (project_id);


--
-- Name: slides uq_slides_project_outline_page; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.slides
    ADD CONSTRAINT uq_slides_project_outline_page UNIQUE (project_id, outline_page_id);


--
-- Name: usage_events usage_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.usage_events
    ADD CONSTRAINT usage_events_pkey PRIMARY KEY (id);


--
-- Name: users users_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (id);


--
-- Name: ix_project_sources_project_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_project_sources_project_id ON public.project_sources USING btree (project_id);


--
-- Name: ix_projects_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_projects_user_id ON public.projects USING btree (user_id);


--
-- Name: ix_slides_project_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_slides_project_id ON public.slides USING btree (project_id);


--
-- Name: ix_usage_events_created_at; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_usage_events_created_at ON public.usage_events USING btree (created_at);


--
-- Name: ix_usage_events_type; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_usage_events_type ON public.usage_events USING btree (type);


--
-- Name: ix_usage_events_visitor_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_usage_events_visitor_id ON public.usage_events USING btree (visitor_id);


--
-- Name: ix_users_email; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ix_users_email ON public.users USING btree (email);


--
-- Name: project_outlines project_outlines_project_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.project_outlines
    ADD CONSTRAINT project_outlines_project_id_fkey FOREIGN KEY (project_id) REFERENCES public.projects(id) ON DELETE CASCADE;


--
-- Name: project_sources project_sources_project_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.project_sources
    ADD CONSTRAINT project_sources_project_id_fkey FOREIGN KEY (project_id) REFERENCES public.projects(id) ON DELETE CASCADE;


--
-- Name: projects projects_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.projects
    ADD CONSTRAINT projects_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;


--
-- Name: slides slides_project_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.slides
    ADD CONSTRAINT slides_project_id_fkey FOREIGN KEY (project_id) REFERENCES public.projects(id) ON DELETE CASCADE;


--
-- Name: usage_events usage_events_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.usage_events
    ADD CONSTRAINT usage_events_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE SET NULL;


--
-- PostgreSQL database dump complete
--

\unrestrict SrEabIjQVfEpGxSHfFtY5XF1nAWYojd8IsV6mVuiyaesLO8QXrU1hdkTQm1FiLj

