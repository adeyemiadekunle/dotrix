def test_engine_imports() -> None:
    import kunl_engine

    assert callable(kunl_engine.ingest_doc)
    assert callable(kunl_engine.scaffold)
    assert not hasattr(kunl_engine, "build_agent")
