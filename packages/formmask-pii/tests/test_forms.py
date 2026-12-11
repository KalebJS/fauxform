"""Form-label PII detection and regex/label merging."""

from __future__ import annotations

from formmask_pii import FormsDetector, LabelDetector, get_detector


def _rows(rows: list[tuple[int, list[tuple[int, str]]]]) -> list[tuple[str, list[float]]]:
    words: list[tuple[str, list[float]]] = []
    for y, items in rows:
        for x, text in items:
            words.append(
                (
                    text,
                    [float(x), float(y), float(x + 6 * len(text)), float(y + 12)],
                )
            )
    return words


def _text(words: list[tuple[str, list[float]]]) -> str:
    return " ".join(text for text, _box in words)


def _employee_form() -> list[tuple[str, list[float]]]:
    return _rows(
        [
            (
                10,
                [
                    (10, "Last"),
                    (17, "Name"),
                    (25, "(Family"),
                    (36, "Name)"),
                    (100, "First"),
                    (110, "Name"),
                    (120, "(Given"),
                    (132, "Name)"),
                ],
            ),
            (24, [(10, "Blake"), (100, "Xavier")]),
            (
                40,
                [
                    (10, "Address"),
                    (22, "(Street"),
                    (36, "Number"),
                    (50, "and"),
                    (58, "Name)"),
                    (130, "Apt."),
                ],
            ),
            (54, [(10, "123"), (22, "Main"), (36, "Street"), (132, "4B")]),
            (
                70,
                [
                    (10, "City"),
                    (20, "or"),
                    (26, "Town"),
                    (80, "State"),
                    (110, "ZIP"),
                    (121, "Code"),
                ],
            ),
            (84, [(10, "Portland"), (82, "OR"), (112, "97205")]),
            (
                100,
                [(10, "U.S."), (18, "Social"), (30, "Security"), (44, "Number")],
            ),
            (
                114,
                [(10 + 8 * index, str(9 - index)) for index in range(9)],
            ),
            (130, [(10, "Signature"), (27, "of"), (34, "Employee")]),
            (144, [(10, "Casey"), (24, "Blake")]),
        ]
    )


def _by_type(candidates, pii_type: str):
    return [item for item in candidates if item.pii_type == pii_type]


def test_forms_detector_finds_labeled_values() -> None:
    words = _employee_form()
    candidates = FormsDetector().detect(
        _text(words),
        page=1,
        page_type="employee",
        words=words,
    )

    assert [item.text for item in _by_type(candidates, "last_name")] == ["Blake"]
    assert [item.text for item in _by_type(candidates, "first_name")] == ["Xavier"]
    assert [item.text for item in _by_type(candidates, "address")] == [
        "123 Main Street"
    ]
    assert [item.text for item in _by_type(candidates, "apt")] == ["4B"]
    assert [item.text for item in _by_type(candidates, "city")] == ["Portland"]
    assert [item.text for item in _by_type(candidates, "state")] == ["OR"]
    assert [item.text for item in _by_type(candidates, "zip")] == ["97205"]
    assert [item.text for item in _by_type(candidates, "person")] == ["Casey Blake"]

    ssn = _by_type(candidates, "ssn")
    assert len(ssn) == 1
    assert ssn[0].text == "9 8 7 6 5 4 3 2 1"
    # The 9 digit words are x=10..74 with a 6pt width, so the union ends at 80.
    assert ssn[0].box == [10.0, 114.0, 80.0, 126.0]
    assert all(item.page == 1 for item in candidates)
    assert all(item.page_type == "employee" for item in candidates)


def test_forms_detector_rejects_prose_below_a_label() -> None:
    words = _rows(
        [
            (10, [(10, "Address")]),
            (24, [(10, "This"), (32, "is"), (40, "not"), (50, "an"), (58, "address")]),
            (40, [(10, "Apt.")]),
            (54, [(10, "the")]),
            (70, [(10, "City")]),
            (84, [(10, "The")]),
        ]
    )
    candidates = FormsDetector().detect(
        _text(words),
        page=1,
        page_type="page_1",
        words=words,
    )
    assert not _by_type(candidates, "address")
    assert not _by_type(candidates, "apt")
    assert not _by_type(candidates, "city")


def test_forms_detector_keeps_values_that_contain_label_words() -> None:
    words = _rows(
        [
            (10, [(10, "Address")]),
            (24, [(10, "123"), (22, "State"), (40, "Street")]),
            (40, [(10, "City")]),
            (54, [(10, "State"), (22, "College")]),
        ]
    )
    candidates = FormsDetector().detect(
        _text(words),
        page=1,
        page_type="page_1",
        words=words,
    )
    assert [item.text for item in _by_type(candidates, "address")] == [
        "123 State Street"
    ]
    assert [item.text for item in _by_type(candidates, "city")] == ["State College"]


def test_forms_detector_dedupes_regex_and_label_email() -> None:
    words = _rows(
        [
            (10, [(10, "E-mail"), (40, "Address")]),
            (24, [(10, "alice@example.com")]),
        ]
    )
    candidates = FormsDetector().detect(
        _text(words),
        page=1,
        page_type="page_1",
        words=words,
    )
    emails = _by_type(candidates, "email")
    assert len(emails) == 1
    assert emails[0].text == "alice@example.com"
    assert emails[0].source == "regex"


def test_label_detector_without_words_returns_nothing() -> None:
    assert LabelDetector().detect("Last Name\nBlake", page=1) == []


def test_forms_detector_finds_common_inline_name_labels() -> None:
    words = _rows(
        [
            (10, [(10, "Holder"), (50, "name:"), (90, "Kaleb"), (125, "Smith")]),
            (40, [(10, "Prepared"), (62, "by:"), (90, "Kaleb"), (125, "Smith")]),
            (
                70,
                [(10, "Authorized"), (74, "signer:"), (126, "Kaleb"), (161, "Smith")],
            ),
            (100, [(10, "Signature:"), (80, "Kaleb"), (115, "Smith")]),
        ]
    )
    candidates = FormsDetector().detect(
        _text(words),
        page=1,
        page_type="notes",
        words=words,
    )

    assert [
        (item.text, item.label) for item in _by_type(candidates, "person")
    ] == [
        ("Kaleb Smith", "Holder name"),
        ("Kaleb Smith", "Prepared by"),
        ("Kaleb Smith", "Authorized signer"),
        ("Kaleb Smith", "Signature"),
    ]


def test_forms_detector_prefers_an_inline_value_over_the_next_label() -> None:
    words = _rows(
        [
            (
                10,
                [(10, "Authorized"), (74, "signer:"), (126, "Kaleb"), (161, "Smith")],
            ),
            (40, [(10, "Date:"), (60, "03/15/1985")]),
        ]
    )
    candidates = FormsDetector().detect(
        _text(words),
        page=1,
        page_type="notes",
        words=words,
    )

    assert [
        (item.text, item.label) for item in _by_type(candidates, "person")
    ] == [("Kaleb Smith", "Authorized signer")]


def test_forms_detector_finds_a_bare_date_label() -> None:
    words = _rows([(10, [(10, "Date:"), (60, "03/15/1985")])])
    candidates = FormsDetector().detect(
        _text(words),
        page=1,
        page_type="notes",
        words=words,
    )

    dates = _by_type(candidates, "date")
    assert [(item.text, item.label) for item in dates] == [
        ("03/15/1985", "Date")
    ]


def test_factory_returns_forms_detector() -> None:
    detector = get_detector("forms")
    assert isinstance(detector, FormsDetector)
    assert detector.name == "forms"
