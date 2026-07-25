def test_shell_page_is_traditional_chinese(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert 'lang="zh-Hant"' in response.text
    assert "Song Hub" in response.text
    assert "廣東歌收藏工具" in response.text
