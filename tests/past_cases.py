"""Texts and edits that once went wrong in a fuzz run, written down as they were.

Each case is a text and a list of edits: document (None is the whole file), method, arguments, options."""

from __future__ import annotations

from typing import Any

inf, nan = float("inf"), float("nan")

CASES: list[tuple[str | bytes, list[tuple[int | None, str, tuple[Any, ...], dict[str, Any]]]]] = [
    (
        '"?k" : 012\nk,:\n  ? é\n  :\n    "-k": [\n      \'...\',\n      {"": ~, k3: \'&a\'}\n    ]\n    "?k":   -7 \n    null: web\n    "[k": 1\n',
        [(0, "set", ((), {"?k": 12}), {}), (0, "set", ((), {"?k": 1.5}), {}), (0, "set", ((), "b"), {})],
    ),
    (
        "k1:\n null: null \n",
        [
            (0, "set_comment", (("k1", None), None), {"above": False}),
            (0, "rename", (("k1", None), "a#b"), {}),
            (0, "delete", (("k1", "a#b"),), {"comments": False}),
        ],
    ),
    (
        "---\nhttp://x: # ]\n#\n- '2001-12-14'\t# '\"\n # note\n- 'a b' # ]\n- - ':a'\t# x: y\n\n\n  - - 1\n  \n    - - '@at'\n  - 42\t# c\n  - - - '*b'\n- !Ref \"bom\\ufeffx\"\n# note\n\na b: # '\"\n  true : >\n\n    last\n  '[k': # c\n    k2 :\n      '-k' :   '...'  # ]\n      on:   '- d' # c\n      a#b : 0o17  # c\n\n  no: \n    k3:\n    - |-\n\n    #\n    - |+ \n\n      trail  \n    a b: \n    - 'no'\t# '\"\n    - !x 42\n\n    '-k' : '\\n'\n    x.y/z : '[y]'\n\n  80: |\n    '\n\n    '\n",
        [
            (0, "set", (("http://x", 2, 3), "2001-12-14"), {}),
            (0, "insert_at", (("a b", "no", "a b"), 1, {}), {}),
            (0, "set", (("a b", "no"), {"ports": ["::", "\n", []]}), {}),
        ],
    ),
    ("\ufeffb: 012\t# c\nk1 : 1.10\n...\n", [(0, "set", (("b",), "---\n"), {}), (0, "delete", (("b",),), {"comments": True})]),
    (
        "\r\n# a: b\r\n#\r\ntrue: |+ \r\n '\r\n a: b\r\n '\r\n a: b\r\nx.y/z : # c\r\n  \r\nb: # x: y\r\n",
        [
            (0, "set", (("image",), "trail "), {}),
            (0, "set", (("b",), {":k": ["on", "no"]}), {}),
            (0, "delete", (("x.y/z",),), {"comments": True}),
            (0, "delete", (("b", ":k"),), {"comments": True}),
        ],
    ),
    (
        '---\nx.y/z:   \'{x}\' \n"": \n  - !Ref 42\n1a: "trail "\nimage: !Ref |2\n    deep\n    deep\n\n  echo hi',
        [
            (0, "set", (("",), "`t`"), {}),
            (0, "set", (("image",), [True, None, {"[k": 1.0}]), {}),
            (0, "set_comment", (("image",), "# x: y"), {"above": False}),
            (0, "set", (("image", 2), 0), {}),
        ],
    ),
    ("on:   {b : '012', env: 0o17}\n", [(0, "set", ((), {}), {}), (0, "set", ((), "nginx:1.25"), {})]),
    (
        '--- # doc\n- web\n- "[k" : .inf\n- "?k": 3.14\n  http://x :\n  - ":"\n',
        [
            (0, "insert_at", ((), 0, "1.10"), {}),
            (0, "delete", ((3, "?k"),), {"comments": False}),
            (0, "set", ((), ["1.10", "web", {"[k": inf}, "a\r\nb"]), {}),
        ],
    ),
    (
        'k,: &n1\r\n    name :   [\r\n        {name: N},\r\n        ":k": \'- d\',\r\n\r\n        -7\t# ]\r\n    ]\r\n---\r\na:   []\r\nc :\r\n-\t# c\r\n    "{k":   &n2 \r\n    -   \'}\' \r\n  \r\n    -   ":k":   &n3 port \r\n   #\r\n        k2: "ls\\u2028x"\r\n    -   "\\"dq\\"" \r\n    "\'q\'" : \r\n    -   [\r\n        *n3,\r\n        #\r\n        \'?\',\r\n        \'*b\' \r\n     ]\r\n    no: 012\r\n    "-k": db\r\n  \r\n-   env :   &n4 \'- d\'\r\n    ports :   3.14 \r\n    # - x\r\n    80: \'a:\'\r\n    c :\r\n        a#b: "bell\\u0007"\r\n        é : &n5 image\t# x: y\r\n        no: [ [ ">", =, ],"-" ]\r\n-   "a: b":\t# \'"\r\n        a b: \'\'\r\n        #\r\n        "-k":   .inf\t# c\r\ntrue: [[\r\n    port,\r\n  \r\n    a#b: 日本,\r\n], "?k": on]\r\nname: &n6 null\t# ]',
        [(0, "rename", (("k,", "name", 0, "name"), "?k"), {}), (1, "set", (("c", 0), [-0.0, -5, "b"]), {})],
    ),
    (
        '\ufeff--- # doc\r\n-   -0.0\r\n-\r\n    -   a#b:   \'*b\'\r\n    -   image:\r\n        -   [b, "a: b",]\r\n\r\n        on :  # \'"\r\n        -\r\n            "a: b" : |\r\n                last\r\n                a: b\r\n            true:   \'a:\' \r\n        - \r\n            x.y/z: 0o17\r\n            k3: 1e3  # x: y\r\n            a: ">"\r\n        -   { é : 0o17,k2,env: "trail " } \r\n        -   {\r\n            a b: "nbsp\\u00a0x",\t# c\r\n            "http://x": "a,b"\r\n        }\r\n        "\'q\'": "a:"\r\n        http://x:   nginx:1.25\r\n\r\n    -   null \r\n    -   ""\r\n-\r\n    -\r\n-   {on: "ls\\u2028x",image: 0x1F,b: \'#c\'}\r\n',
        [
            (0, "set", ((1, 1, "on", 2, "env"), "--port=80"), {}),
            (0, "set", ((1, 1, "on", 0), ["~", {"on": "a: b", "name": inf, "é": 1}]), {}),
            (0, "set", ((1, 1, "on", 3), "a]"), {}),
            (
                0,
                "set",
                (
                    (),
                    [
                        -0.0,
                        [
                            {"a#b": "*b"},
                            {
                                "image": [["a: b"]],
                                "on": [
                                    ["~", {"on": "a: b", "name": inf, "é": 1}],
                                    {"x.y/z": 15, "k3": 1000.0, "a": ">"},
                                    {"é": 15, "k2": None, "env": "--port=80"},
                                    "a]",
                                ],
                                "'q'": "a:",
                                "http://x": "nginx:1.25",
                            },
                            None,
                            "",
                        ],
                        [None],
                        {"on": "ls\u2028x", "image": 31, "b": "#c"},
                    ],
                ),
                {},
            ),
        ],
    ),
    (
        '{\n   "true": "1",\n   x.y/z : "two\n   lines\\n"\n}\n',
        [
            (0, "set", (("?k",), {"?k": "db"}), {}),
            (0, "rename", (("?k",), "a: b"), {}),
            (0, "delete", (("a: b", "?k"),), {"comments": False}),
            (0, "set", (("a: b",), 1.0), {}),
        ],
    ),
    (
        '---\n{\n "k3":"{x}",\n "": null\n}\n',
        [
            (0, "delete", (("",),), {"comments": True}),
            (0, "set", (("",), "100%"), {}),
            (0, "set", (("x.y/z",), "|"), {}),
            (0, "delete", (("",),), {"comments": False}),
        ],
    ),
    (
        "- \r\n  -   \"ls\\u2028x\"\r\n  -   -   '#c' \r\n      -   '-k':\r\n            é:   012\r\n            true: &n1 '---'\r\n            k,: \"bom\\ufeffx\" \r\n            '' :   &n2 'trail '\r\n          '''q''': *n1\r\n          # a: b\r\n          a : &n3 '1_000'\r\n          name: \r\n            -   1.10\r\n  -   'name'\r\n  -   .NaN\r\n",
        [
            (
                0,
                "set",
                (
                    (),
                    [
                        [
                            {"http://x": -5, "true": 1e16},
                            ["#c", {"-k": {"é": 12, True: "---", "": "trail "}, "'q'": "---", "a": "1_000"}],
                            "name",
                            nan,
                        ]
                    ],
                ),
                {},
            ),
            (0, "set_comment", ((0, 0, "true"), "# x: y"), {"above": False}),
            (0, "set", ((0, 1, 1, "-k", "1a"), "a\n\nb\n"), {}),
        ],
    ),
    (
        '- &n1 0x1F # ]\n\n- [~, {env: 012,1a: "12:30:45",b: y}]\n',
        [
            (0, "set", ((1, 1, "env"), "---"), {}),
            (0, "set", ((0,), {"a: b": "[y]", "é": "a\n\n"}), {}),
            (0, "set_comment", ((0, "a: b"), "'"), {"above": False}),
            (0, "set", ((0,), 1e-07), {}),
        ],
    ),
    (
        '--- # doc\r\nhttp://x: # x: y\r\n  ? "[k"\r\n  :   on\r\n\r\n\r\n"":   https://example.com/a?b=c#d\r\n...\r\n',
        [
            (0, "set", ((), {"http://x": {"[k": "on"}, "": "https://example.com/a?b=c#d"}), {}),
            (0, "set", (("",), "# c\n- d\n"), {}),
        ],
    ),
    (
        '"80": "012"\n\n  \nc: .NaN  # x: y',
        [
            (0, "set", (("80",), None), {}),
            (0, "set", ((), {"80": None, "c": []}), {}),
            (0, "insert_at", (("c",), 0, -5), {}),
            (0, "set", ((), {"80": inf, "c": ["😀"]}), {}),
        ],
    ),
    (
        'http://x: \\\n? true\n:\n  -   x.y/z:\t# x: y\n       no: \'`t`\'\n # note\n       true : \n         -   nginx:1.25  # x: y\n         -   é  # x: y\n  \n         -   |+\n          trail  \n\n          trail  \n          echo hi\n\n         -   "bell\\u0007"\t# c\n  \n       ":k" :\n         #\n         #\n         # note\n         -   100%  # \'"\n         -   "---"  # c\n         -   1e3\t# ]\n  -\n   # - x\n   k,:\n    b: # \'"\n     #\n     é : "bom\\ufeffx"\t# x: y\n  \n    no:\n     a#b:   !Ref 0x1F\n     "-k": port\n     on : !x true\n     "" : -0.0\n   #\n   # - x\n   k3:  # x: y\n  \n     -   >1+  # c\n        deep\n\n\n     -   \\n\n\n   "\'q\'":  # c\n  \n     -   \' lead\'\n  -   "{k": 1e3  # ]\n      ":k":  # ]\n\n       # note\n       1a: -0.0  # ]\n       "{k": 012\t# ]',
        [
            (0, "set", ((True, 0, "x.y/z", True), ["\\"]), {}),
            (0, "insert_at", ((True, 0, "x.y/z", ":k"), 0, -0.0), {}),
            (0, "set_comment", ((True, 1, "k,", "b", "é"), "note"), {"above": False}),
            (
                0,
                "set",
                (
                    (),
                    {
                        True: [
                            {"x.y/z": {"no": "`t`", True: ["\\"], ":k": [-0.0, "100%", "---", 1000.0]}},
                            {"k,": ",", "k3": ["  deep\n\n\n", "\\n"], "'q'": [" lead"]},
                            {"{k": 1000.0, ":k": {"1a": -0.0, "{k": -0.0}},
                        ]
                    },
                ),
                {},
            ),
        ],
    ),
    (
        "\nb: # c\n\n\n  - |+\t# ]\n      - x\n      # not a comment\n  - 'xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx' # x: y\n\n  - \"---\"\t# x: y\n---\n#\na b: {}\ntrue: # '\"\n    \"[k\" : db\n    ? image\n    : .NaN # x: y\n#\n# - x\n\n  \n\nk1:\n    a b:   {k2: 'é'} # x: y\n? \":k\"\n: .NaN  # ]\n--- \n- 80:   '{x}'\n- -\n  # é\n  # note\n  - 'null'\n # note\n- ports: 'null'\n- 'a:'\t# ]\n",
        [
            (0, "delete", (("b", 1),), {"comments": True}),
            (2, "set", ((2, "'q'"), ["db"]), {}),
            (1, "set_comment", ((":k",), None), {"above": True}),
        ],
    ),
    (
        'image: \n    "-k" :   &n1 ":a"\n\na b:   null  # c\na: &n2  # x: y\n    "-k": &n3 \'*b\'\n    "a: b":\n        a#b : &n4 \n            "{k":\n\n            - &n5 \'\'\'q\'\'\' \nenv: 12:30:45\n',
        [
            (0, "set", (("a", "a: b", "a: b"), inf), {}),
            (0, "set", (("a", "a b"), ["nbsp\xa0x", -5]), {}),
            (
                0,
                "set",
                (
                    (),
                    {
                        "image": {"-k": ":a"},
                        "a b": None,
                        "a": {
                            "-k": "*b",
                            "a: b": {"a#b": {"{k": ["=", "# c\n- d\n", True]}, "a: b": inf},
                            "a b": ["nbsp\xa0x", -5],
                        },
                        "env": "12:30:45",
                    },
                ),
                {},
            ),
            (0, "set", (("c",), "é\n日本\n"), {}),
        ],
    ),
    (
        '":k": 0o17\t# x: y\n  \nx.y/z:  # c\n   "[k":\n      k3: 1_000\t# ]\n      # \'\n\n      "[k": # x: y\n\n         "{k": \'-\'\n         #\n         # é\n\n         k2: \'&a\' \n         image : "on"\t# \'"\n\n      "a: b": # c\n         # \'\n         #\n         "?k" :\n           #\n           - \'@at\'\t# x: y\n         k2 :\n           -  # x: y\n\n           - "&a"\n           - \'100%\'\n         "" : \'=\'\n         #\n         # \'\n         true: -7\n\n      a b :\n         env: \n           - "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx" \n         ports: >+\n            \'\n            echo hi\n            last\n   a :   \'@at\'\n\n   "" :   "a:" # \'"\n   a#b : |\n\n      - x\nk2: \n   null:\n     - - "\'q\'": \'1e3\'\n  #\n     - on  # ]\n     - \'true\'\n     #\n     - - "\\\\" \n   "{k":  # \'"\n      # - x\n      k2 : \'trail \'  # x: y\n  \n     #\n   c: |\n      trail  \n      a: b\n      last\n...\n',
        [
            (
                0,
                "set",
                (
                    (),
                    {
                        ":k": 15,
                        "x.y/z": {
                            "[k": {
                                "k3": "1_000",
                                "a: b": {"?k": ["@at"], "k2": [None, "&a", "100%"], "": "=", True: -7},
                                "a b": {
                                    "env": [
                                        "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
                                    ],
                                    "ports": "' echo hi last\n",
                                },
                            },
                            "a": "@at",
                            "": "a:",
                            "a#b": "\n- x\n",
                        },
                        "k2": {
                            None: [[{"'q'": "1e3"}], "on", "true", ["\\"]],
                            "{k": {"k2": "trail "},
                            "c": "trail  \na: b\nlast\n",
                        },
                    },
                ),
                {},
            ),
            (0, "set", (("k2", "{k", "k2"), ["%d"]), {}),
            (0, "set", (("k2", None, 2), {"null": "\\n"}), {}),
        ],
    ),
    (
        '---\n{ ports: N, "{k": 1, "http://x": {} }\n--- \n\nenv : # ]\n  k1:\n    # é\n    "a: b":  # ]\n    - -0.0 # ]\n    #\n    # é\n\n  \n    "" : False\n       #\n    b: >- # c\n      \'\n        deep\n        deep\n      # not a comment\n    "[k":\t# \'"\n      # \'\n      #\n      # \'\n      #\n      #\n      #\n\n      image:   true \n      #\n      b:\n\n"":\t# \'"\nk,: image\na b: 1e3\n',
        [
            (1, "set", (("env", "k1", "[k", "?k"), "a\n\n"), {}),
            (
                1,
                "set",
                (
                    (),
                    {
                        "env": {
                            "k1": {
                                "": False,
                                "b": "'\n  deep\n  deep\n# not a comment",
                                "[k": {"image": True, "b": None, "?k": "a\n\n"},
                            }
                        },
                        "k,": "image",
                        "a b": 1000.0,
                    },
                ),
                {},
            ),
        ],
    ),
    (
        "---\r\n\r\n- '- d'\r\n- |-\r\n # not a comment\r\n '\r\n # not a comment\r\n\r\n",
        [(0, "set", ((), ["- d"]), {}), (0, "set", ((), "1"), {})],
    ),
    (
        "image: +5\nnull:\n  -   '---'\n  -   -   0o17\n  -\nports :\n  '''q''': \n  k,: \n    -   'web'\n  '?k': .inf \n  name: \"bell\\u0007\"\n",
        [
            (0, "set", (("ports", "?k"), "a\n---\nb\n"), {}),
            (0, "set", ((None, 2), [-0.0, True]), {}),
            (0, "set", (("ports", "'q'"), "a\n---\nb\n"), {}),
            (0, "rename", (("ports", "k,"), "http://x"), {}),
        ],
    ),
    (
        "http://x: 80 \n  \n   # é\na : [ 012 ]\ntrue: \n #\n b : 0x1F  # x: y\n 80:  # c\n  - |\t# '\"\n   # not a comment\n   trail  \n  - 012 # x: y\n   #\nnull:   |-\t# c\n trail  \n",
        [
            (0, "set", ((True, "b"), "😀"), {}),
            (0, "delete", ((True, 80, 1),), {"comments": False}),
            (0, "set", ((True, "image"), {}), {}),
            (0, "insert_at", (("a",), 0, 1.0), {}),
        ],
    ),
    (
        '---\n-\n  \n  # a: b\n  \n  a#b : ":a" \n  "": {} # \'"\n  "é":   ","  # ]\n  "no": "a"\n-   |-\n  a: b\n  trail  \n  echo hi\n  # not a comment\n-   ~  # ]\n# a: b\n-   [{c: "#c", on}] # ]',
        [
            (
                0,
                "set",
                (
                    (),
                    [
                        {"a#b": ":a", "é": ",", "no": "a"},
                        "a: b\ntrail  \necho hi\n# not a comment",
                        None,
                        [{"c": "#c", "on": None}],
                    ],
                ),
                {},
            ),
            (
                0,
                "set",
                (
                    (),
                    [
                        {"a#b": ":a", "é": ",", "no": []},
                        "a: b\ntrail  \necho hi\n# not a comment",
                        None,
                        {"a#b": "'q'", "true": 1, "null": 0},
                    ],
                ),
                {},
            ),
            (0, "set", ((0, "k3"), 1e16), {}),
            (0, "delete", ((0, "a#b"),), {"comments": False}),
        ],
    ),
    (
        '  \n-   "foo\\tbar" \n-   {\n  b: False\n}  # c\n-   [port\n   more words]\t# c\n# note\n-\n',
        [
            (0, "set", ((3,), [1.0, {"k,": "%d", "a": -5}]), {}),
            (0, "set", ((1, "b"), {}), {}),
            (0, "set", ((3, 1, ":k"), 100000000000000000000), {}),
            (0, "set", ((1,), -0.0), {}),
        ],
    ),
    (
        '-   42  # ]\r\n-\r\n  -   -   "1_000"\r\n      #\r\n      -   "http://x":   3.14 \r\n# - x\r\n          a b: "image"\r\n          null :   .NaN\r\n          no: 0o17\r\n      -   42\r\n  -   "é" \r\n  -   "name":   "!t"\r\n      ":k": 42 \r\n      "a":\r\n        a#b: 0o17\r\n        c:\r\n          "[k": "x-y"\r\n  \r\n          "b": "80"\r\n          #\r\n          ":k": "1_000"\r\n  -   "<<"',
        [
            (0, "insert_at", ((), 2, "*b"), {}),
            (0, "set", ((1, 0, 0), "a\n---\nb\n"), {}),
            (0, "insert_at", ((), 0, -0.0), {}),
            (0, "set", ((2,), {"k1": -5, "a": ["foo\tbar", {"?k": -0.0, "k1": 1.5, "1a": "---\n"}], "a: b": "y"}), {}),
        ],
    ),
    (
        '--- # doc\n"a: b" : |\n\n  \n # é\n #\né: xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx # c\nname: {} # ]\n',
        [],
    ),
    (
        "\n? !t \ra:\n- b\n\n- 1, ]*x\n: ",
        [
            (0, "set", (("a", 0), "nbsp\xa0x"), {"shared": None}),
            (0, "delete", (("a", 1),), {"comments": False, "shared": "everywhere"}),
            (0, "delete", (("a",),), {"comments": True, "shared": "everywhere"}),
        ],
    ),
    (
        "---\n#, #&x b: {é- b: ",
        [
            (0, "set", (("é", "z"), "a,b"), {"create": True, "shared": None}),
            (0, "set", (("é", "z"), "---\n"), {"shared": None}),
            (0, "set", (("-k", "z"), "*b"), {"create": True, "shared": "here"}),
        ],
    ),
    ("a:\n\ufeff<<: ", []),
    (
        "  \r\t\\n\ufeff>",
        [
            (0, "set", ((), None), {"shared": "everywhere"}),
            (0, "set", (("http://x", "z"), "'q'"), {"create": True, "shared": None}),
            (0, "rename", (("http://x",), "image"), {}),
        ],
    ),
    (
        "\r\n- \n    1",
        [
            (0, "set", ((0,), [1e-07, [[0], "it's", "# c\n- d\n"]]), {"shared": "everywhere"}),
            (0, "set", ((0, 1, 0), ["\ttab\nz\n", ":a"]), {"shared": None}),
            (0, "rename", ((0, 1), "[k"), {}),
        ],
    ),
    (
        "- b\n#\\n",
        [
            (0, "set", (("?k", "z"), "~"), {"create": True, "shared": "here"}),
            (0, "set", ((), ["a\nb\n", "{x}"]), {"shared": None}),
            (0, "insert_at", ((), 1, "1.10"), {"shared": "everywhere"}),
        ],
    ),
    (
        "!!str \n- \n    !t ",
        [
            (0, "set", ((0,), "="), {"shared": "here"}),
            (0, "set", ((0,), ["a\r\nb", "a\n\nb\n"]), {"shared": None}),
            (0, "set", ((0, 0, "{k", "z"), "a\n\nb\n"), {"create": True, "shared": "here"}),
        ],
    ),
    (
        "? ",
        [
            (0, "insert_at", ((None,), 0, "a\n---\nb\n"), {"shared": "everywhere"}),
            (0, "rename", ((None,), "é"), {}),
            (0, "rename", ((), "'q'"), {}),
        ],
    ),
    (
        "? |\n  |",
        [
            (0, "set", (("|",), "a\n\nb\n"), {"shared": "here"}),
            (
                0,
                "insert_at",
                ((), 1, {"'q'": ["a: b", "1.10", {"http://x": 1.0, "image": "@at"}], "b": 100000000000000000000}),
                {"shared": "everywhere"},
            ),
            (0, "insert_at", (("|",), 2, "?"), {"shared": None}),
        ],
    ),
    ("a:\n\ufeff'x'b: ", []),
    (
        "\n\t>-\n",
        [
            (0, "set", ((), [":"]), {"shared": None}),
            (0, "set", ((0, "?k", "z"), '"dq"'), {"create": True, "shared": "everywhere"}),
            (0, "rename", ((0,), "80"), {}),
        ],
    ),
    (
        "\n\n  !!str \r\n|2+\n  ---\n",
        [
            (0, "set", ((), "x-y"), {"shared": "here"}),
            (0, "set", ((), [None, ":", "it's"]), {"shared": "here"}),
            (0, "set_comment", ((), "c"), {"above": True}),
        ],
    ),
    (
        "  é'x'\r\n'x'",
        [
            (0, "set", ((), None), {"shared": "everywhere"}),
            (0, "rename", ((), "null"), {}),
            (0, "set", (("k,", "z"), ["%d"]), {"create": True, "shared": "here"}),
        ],
    ),
    (
        '? |\n    "y"  ',
        [
            (0, "set", (("1a", "z"), "\n\na"), {"create": True, "shared": "everywhere"}),
            (0, "set_comment", ((), "# d"), {"above": True}),
            (0, "set_comment", ((), None), {"above": False}),
        ],
    ),
    (
        "b: !t #{a: 1}\n  |\n\n  - \\",
        [
            (0, "set", (("b",), [None, [0, [], "::"]]), {"shared": "everywhere"}),
            (0, "insert_at", (("b", 1, 1), 1, "a\n\n"), {"shared": None}),
            (0, "set", (("b", 1, "1a", "z"), "é\n日本\n"), {"create": True, "shared": None}),
        ],
    ),
    (
        '!!str \ré"\t{a: 1}',
        [
            (0, "delete", ((),), {"comments": True, "shared": "everywhere"}),
            (0, "set", ((), ["[y]", {"'q'": 0}]), {"shared": "here"}),
            (0, "insert_at", ((1, "'q'"), 2, 0), {"shared": "everywhere"}),
        ],
    ),
    (
        "!t  # c\n: ",
        [
            (0, "set", ((), [1.5, False]), {"shared": "here"}),
            (0, "delete", ((1,),), {"comments": False, "shared": None}),
            (0, "rename", ((0,), "{k"), {}),
        ],
    ),
    (
        "{  &x }\r\n",
        [
            (0, "set", ((None,), "N"), {"shared": "everywhere"}),
            (0, "rename", ((None,), "on"), {}),
            (0, "set_comment", ((None,), "# d"), {"above": False}),
        ],
    ),
    ("a:\n\ufeff}a: 1\n", []),
    (
        '- !!str \\ [a]"y"<<: [ # c\n\r\n]\n',
        [
            (0, "insert_at", ((0, '\\ [a]"y"<<'), 1, ["\ttab\nz\n"]), {"shared": None}),
            (0, "rename", ((0, '\\ [a]"y"<<', 0), "k3"), {}),
            (0, "set", ((0, "", "z"), inf), {"create": True, "shared": "here"}),
        ],
    ),
    (
        "\t!t ",
        [
            (0, "rename", ((), "on"), {}),
            (0, "set", (("'q'", "z"), ["a,b", [[True, False, 0], 0], "@at"]), {"create": True, "shared": None}),
            (0, "set", ((), ["db"]), {"shared": None}),
        ],
    ),
    (
        "a:\n#'|",
        [
            (0, "set", (("a",), "x \n y\n"), {"shared": None}),
            (0, "set", (("[k", "z"), "a\r\nb"), {"create": True, "shared": "here"}),
            (0, "set", (("[k",), 1), {"shared": None}),
        ],
    ),
    (
        "\n? \n    |2+\n\n  - 1!!str }\\\t}|",
        [
            (0, "set_comment", (("\n- 1!!str }\\\t}|",), "c"), {"above": False}),
            (0, "set_comment", ((), "# d"), {"above": True}),
            (0, "insert_at", ((), 2, "a b"), {"shared": "everywhere"}),
        ],
    ),
    (
        "\n    \\n\t---\né{\n\\n, \n\t",
        [
            (0, "set", ((), {"k1": "on", "no": "a\n\n", "[k": [-5, 1e-07, "%d"]}), {"shared": "here"}),
            (0, "delete", (("[k",),), {"comments": False, "shared": "everywhere"}),
            (0, "delete", ((),), {"comments": False, "shared": "everywhere"}),
        ],
    ),
    (
        "\r\n- \n a",
        [
            (0, "set", ((0,), "a\n\n"), {"shared": "here"}),
            (
                0,
                "set",
                (
                    (0,),
                    {
                        "[k": [],
                        "k3": 1,
                        "": {
                            "a": [100000000000000000000, "1", "x \n y\n"],
                            "http://x": {"1a": "a\r\nb", "x.y/z": "image", "80": inf},
                        },
                    },
                ),
                {"shared": "here"},
            ),
            (0, "set", ((0, "", "http://x", "x.y/z"), "*b"), {"shared": None}),
        ],
    ),
    (
        "!t  # c\n |\n: ",
        [
            (0, "insert_at", ((), 2, "~"), {"shared": None}),
            (0, "set", ((), ["a", "N"]), {"shared": "here"}),
            (0, "set_comment", ((0,), "c"), {"above": False}),
        ],
    ),
    (
        "\n  -   1'x'|2+\n\n  - \\",
        [
            (0, "set", ((0,), {}), {"shared": None}),
            (0, "rename", ((), "80"), {}),
            (0, "set", ((0, "c", "z"), True), {"create": True, "shared": None}),
        ],
    ),
    (
        "\r\n\n- \n    !!str \n- \\1",
        [
            (0, "set", ((0,), ["é\n日本\n", 1.5, "image"]), {"shared": None}),
            (0, "set", ((1, "a b", "z"), 1e-07), {"create": True, "shared": "everywhere"}),
            (0, "delete", ((0,),), {"comments": False, "shared": "everywhere"}),
        ],
    ),
    (
        "- \n    !!str  # c\n",
        [
            (0, "set", ((0,), [1e-07, ">"]), {"shared": None}),
            (0, "set", ((0, "ports", "z"), "x-y"), {"create": True, "shared": "here"}),
            (0, "set", ((0, 0, "?k", "z"), "`t`"), {"create": True, "shared": "everywhere"}),
        ],
    ),
    (
        b'":k":\r\n-   &n1\r\n-   \xe6\x97\xa5\xe6\x9c\xac \r\n-   \' lead\'  # ]\r\n-   &n2\r\n  -\r\n    -   "@at" \r\n    -   db\r\n     *1\r\n-  n1\r\na b: *n2\r\nk1:\r\n-   3.14\r\n? http://x\r\n: 1e3\r\n',
        [
            (0, "rename", (("a b",), "a: b"), {}),
            (0, "set", ((":k",), [{"no": "https://example.com/a?b=c#d"}, {"k1": [], "env": ["a\nb\n"]}]), {"shared": None}),
            (
                0,
                "set",
                (
                    (),
                    {
                        ":k": ["日本", " lead", [["db *1"]], "n1"],
                        "a: b": [["@at", "tab\there"]],
                        "k1": [3.14],
                        "http://x": 1000.0,
                    },
                ),
                {"shared": "everywhere"},
            ),
        ],
    ),
    (
        "\\n- > b: {  &x !!str  \r\r\n}",
        [
            (0, "set", (("\\n- > b", "?k", "z"), ":a"), {"create": True, "shared": "here"}),
            (0, "set", (("\\n- > b", "?k"), "x \n y\n"), {"shared": None}),
            (0, "insert_at", (("\\n- > b", "?k"), 1, "a\n\n"), {"shared": "everywhere"}),
        ],
    ),
    ('  \n"{k": >3 \n   a: b\n"-k":   \'>\'', [(0, "set", (("{k",), "a: b"), {})]),
    ("é: [\n 'x\n # y',\n \"foo\", \n # é\n {k2: 1}\n]\n", [(0, "set_comment", (("é", 1), "c"), {"above": True})]),
    ("a: 1e3\n more words \n", [(0, "set", (("a",), "1_000"), {})]),
]
