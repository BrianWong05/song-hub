def test_text_search_returns_inspectable_results(client):
    response = client.get("/api/search", params={"q": "喜帖街"})
    assert response.status_code == 200
    results = response.json()["results"]
    assert len(results) == 1
    result = results[0]
    assert result["source_ref"] == "youtube:dQw4w9WgXcQ"
    assert result["channel"] == "謝安琪 - Topic"
    assert result["duration_seconds"] == 233
    assert result["thumbnail_url"].startswith("https://")
    assert result["eligible"] is True
