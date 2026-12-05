def test_engine_imports() -> None:
    import dotrix_engine

    assert callable(dotrix_engine.ingest_doc)
    assert callable(dotrix_engine.scaffold)
    assert not hasattr(dotrix_engine, "build_agent")
