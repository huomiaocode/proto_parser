import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import importlib

import pytest

proto_parser = importlib.import_module("proto_parser")


def parse_text(tmp_path, content):
    # Match the parser's default text encoding and preserve input line endings.
    proto_file = tmp_path / "input.proto"
    proto_file.write_text(content, newline="")
    info = proto_parser.ProtoInfo()
    info.parseProto(str(proto_file))
    return info


def test_standalone_chinese_message_comment(tmp_path):
    info = parse_text(
        tmp_path,
        "// 中文注释\nmessage Msg1 {\n    uint32 id = 1;\n}\n",
    )

    assert len(info.messageInfos) == 1
    message = info.messageInfos[0]
    assert (message.name, message.comments) == ("Msg1", "中文注释")
    assert [(item.name, item.serial) for item in message.items] == [("id", 1)]


def test_repository_sample_message_comments(tmp_path):
    sample = Path(__file__).resolve().parents[1] / "test.proto"
    info = parse_text(tmp_path, sample.read_text(encoding="utf-8"))

    assert len(info.messageInfos) == 5
    assert {message.name: message.comments for message in info.messageInfos} == {
        "Msg1": "消息1",
        "DataItem": "数据项",
        "Msg2": "消息2",
        "Msg21": "消息21",
        "Msg22": "消息22",
    }
    msg1 = next(message for message in info.messageInfos if message.name == "Msg1")
    assert [(item.name, item.fieldType, item.serial) for item in msg1.items] == [
        ("id", "uint32", 1),
        ("name", "string", 2),
        ("nickname", "string", 3),
    ]


def test_message_without_leading_comment(tmp_path):
    info = parse_text(
        tmp_path,
        "message Plain {\n"
        "    required uint32 id = 1;\n"
        "    string name = 2;\n"
        "}\n",
    )

    assert len(info.messageInfos) == 1
    message = info.messageInfos[0]
    assert (message.name, message.comments) == ("Plain", "")
    assert [
        (item.optType, item.fieldType, item.name, item.serial, item.comments)
        for item in message.items
    ] == [
        ("required", "uint32", "id", 1, ""),
        ("optional", "string", "name", 2, ""),
    ]


@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_consecutive_message_comments_do_not_leak(tmp_path, newline):
    content = newline.join(
        [
            "    // 第一条 message {doc}",
            "    message First {",
            "        uint32 id = 1;",
            "    }",
            "    // 第二条消息",
            "    message Second {",
            "        uint32 count = 2; // 字段注释",
            "    }",
            "    message Plain {",
            "        string value = 3;",
            "    }",
            "",
        ]
    )
    info = parse_text(tmp_path, content)

    assert [(message.name, message.comments) for message in info.messageInfos] == [
        ("First", "第一条 message {doc}"),
        ("Second", "第二条消息"),
        ("Plain", ""),
    ]
    assert [
        [(item.name, item.serial) for item in message.items]
        for message in info.messageInfos
    ] == [[("id", 1)], [("count", 2)], [("value", 3)]]


def test_field_trailing_comments_are_preserved(tmp_path):
    info = parse_text(
        tmp_path,
        "message Detail {\n"
        "    required uint32 id = 1; // 标识 {id}\n"
        "    repeated string labels = 2; // 标签\n"
        "}\n",
    )

    assert len(info.messageInfos) == 1
    message = info.messageInfos[0]
    assert (message.name, message.comments) == ("Detail", "")
    assert [
        (item.optType, item.fieldType, item.name, item.serial, item.comments)
        for item in message.items
    ] == [
        ("required", "uint32", "id", 1, "标识 {id}"),
        ("repeated", "string", "labels", 2, "标签"),
    ]


@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_previous_message_trailing_comment_does_not_leak(tmp_path, newline):
    content = newline.join(
        [
            "message First {",
            "    uint32 id = 1;",
            "} // First 的尾注释",
            "message Second {",
            "    string name = 2;",
            "}",
            "",
        ]
    )
    info = parse_text(tmp_path, content)

    assert [(message.name, message.comments) for message in info.messageInfos] == [
        ("First", ""),
        ("Second", ""),
    ]
    assert [
        [(item.optType, item.fieldType, item.name, item.serial) for item in message.items]
        for message in info.messageInfos
    ] == [[("optional", "uint32", "id", 1)], [("optional", "string", "name", 2)]]
    assert "First 的尾注释" not in [message.comments for message in info.messageInfos]


@pytest.mark.parametrize("indent", ["    ", "\t"], ids=["spaces", "tab"])
def test_indented_standalone_comment_keeps_comment_prefix(tmp_path, indent):
    info = parse_text(
        tmp_path,
        f"{indent}// 缩进中文注释\n"
        f"{indent}message Indented {{\n"
        f"{indent}    uint32 id = 1;\n"
        f"{indent}}}\n",
    )

    assert len(info.messageInfos) == 1
    message = info.messageInfos[0]
    assert (message.name, message.comments) == ("Indented", "缩进中文注释")
    assert [
        (item.optType, item.fieldType, item.name, item.serial, item.comments)
        for item in message.items
    ] == [("optional", "uint32", "id", 1, "")]


@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_nested_message_consumption_preserves_comment_ownership(tmp_path, newline):
    for first_comment, second_comment in [
        ("", ""),
        ("First 的前置注释", "Second 的前置注释"),
    ]:
        lines = []
        if first_comment:
            lines.append(f"// {first_comment}")
        lines.extend(
            [
                "message First {",
                "    required uint32 id = 1;",
                "} // First 的尾注释",
            ]
        )
        if second_comment:
            lines.append(f"// {second_comment}")
        lines.extend(
            [
                "message Second {",
                "    message Child {",
                "        optional string label = 2; // Child 字段注释",
                "    }",
                "    required int32 count = 3;",
                "}",
                "",
            ]
        )
        info = parse_text(tmp_path, newline.join(lines))

        assert [(message.name, message.comments) for message in info.messageInfos] == [
            ("First", first_comment),
            ("Child", ""),
            ("Second", second_comment),
        ]
        assert [
            [
                (item.optType, item.fieldType, item.name, item.serial, item.comments)
                for item in message.items
            ]
            for message in info.messageInfos
        ] == [
            [("required", "uint32", "id", 1, "")],
            [("optional", "string", "label", 2, "Child 字段注释")],
            [("required", "int32", "count", 3, "")],
        ]
        assert "First 的尾注释" not in [
            message.comments for message in info.messageInfos
        ]
