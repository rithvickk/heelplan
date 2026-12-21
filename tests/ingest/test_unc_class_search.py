"""Class Search parser tests on a made-up page in reports.unc.edu's markup."""

from heelplan.ingest.unc_class_search import parse_class_search, parse_schedule, strip_comments

PAGE = """
<table><thead><tr><th scope="col">Subject</th><th scope="col">Catalog Number</th></tr></thead>
<tbody>
<tr><!-- subject --><td rowspan="3"><strong>COMP</strong></td>
<td rowspan="2"><strong>110</strong></td><td></td><td>001</td><td>1111</td>
<td>Intro Programming</td><td>2027 Spring</td><td>3.0</td><td>01/06/2027 - 05/06/2027</td>
<td>MWF 09:05 AM-09:55 AM</td><!-- removed / <td>Prof Hidden</td> -->
<td>In-Person (On Campus)</td><td class="">12</td></tr>
<tr><td></td><td>002</td><td>2222</td><td>Intro Programming</td><td>2027 Spring</td>
<td>3.0</td><td>01/06/2027 - 05/06/2027</td><td>TTH 12:30 PM-01:45 PM</td>
<td>In-Person (On Campus)</td><td class="text-required-red">0</td></tr>
<tr><td rowspan="1"><strong>89H</strong></td><td>BUSI 89H</td><td>001</td><td>3333</td>
<td>First-Year Seminar</td><td>2027 Spring</td><td>1.5</td><td>01/06/2027 - 05/06/2027</td>
<td>Schedule unknown</td><td>Remote Only</td><td>5</td></tr>
</tbody></table>
"""


def test_parses_every_section_with_rowspans() -> None:
    sections = parse_class_search(PAGE)
    assert [(s["course"], s["section"]) for s in sections] == [
        ("COMP 110", "001"),
        ("COMP 110", "002"),
        ("COMP 89H", "001"),
    ]
    first, second, third = sections
    assert first["meetings"] == [{"days": "MWF", "start": "09:05", "end": "09:55"}]
    assert first["available_seats"] == 12 and first["credits"] == 3
    assert second["meetings"] == [{"days": "TR", "start": "12:30", "end": "13:45"}]
    assert second["available_seats"] == 0
    assert third["meetings"] == [] and third["credits"] == 1.5 and third["mode"] == "Remote Only"


def test_hidden_data_is_never_read() -> None:
    assert "Prof Hidden" not in strip_comments(PAGE)
    assert "Prof Hidden" not in str(parse_class_search(PAGE))


def test_schedule_edge_cases() -> None:
    assert parse_schedule("MTWTHF 12:00 PM-12:50 PM") == [
        {"days": "MTWRF", "start": "12:00", "end": "12:50"}
    ]
    assert parse_schedule("SA 09:00 AM-12:00 PM") == []  # weekend: not schedulable here
    assert parse_schedule("TBA") == []
