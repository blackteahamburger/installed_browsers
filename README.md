<table>
<div align="center">
<img src="https://img.shields.io/github/created-at/undeflorate/installed_browsers?logo=github&label=since">
<img src="https://img.shields.io/pypi/l/installed-browsers?logo=pypi&logoColor=yellow&color=white">
<img src="https://img.shields.io/pypi/dm/installed-browsers?logo=pypi&logoColor=yellow">
<img src="https://img.shields.io/github/watchers/undeflorate/installed_browsers?logo=github&style=flat">
</div>
<div align="center">
<img src="https://img.shields.io/github/commit-activity/t/undeflorate/installed_browsers?logo=github">
<img src="https://img.shields.io/github/last-commit/undeflorate/installed_browsers/master?logo=github">
</div>
<div align="center">
<img src="https://img.shields.io/github/deployments/undeflorate/installed_browsers/production?logo=github&label=deployment">
<img src="https://img.shields.io/pypi/status/installed-browsers?logo=pypi&logoColor=yellow">
<img src="https://img.shields.io/github/actions/workflow/status/undeflorate/installed_browsers/python-app.yml?branch=master&logo=githubactions&logoColor=white&label=test%20automation">
<img src="https://img.shields.io/codecov/c/github/undeflorate/installed_browsers/master?logo=codecov">
</div>
<div align="center">
<img src="https://img.shields.io/github/issues/undeflorate/installed_browsers?logo=github">
<img src="https://img.shields.io/pypi/pyversions/installed-browsers?logo=python&logoColor=green">
<img src="https://img.shields.io/github/v/release/undeflorate/installed_browsers?logo=github">
<img src="https://img.shields.io/pypi/v/installed-browsers?logo=pypi&logoColor=yellow">
</div>
</table>

# installed browsers
A simple python library to help you identify the installed browsers in your host operating system.

## functions you can do with this library
+ identify installed browsers
+ identify default browser
+ get specific browser details
+ get specific browser version

## supported Python versions
Python 3.10 through 3.15.

## supported operating systems
+ linux
+ macos
+ windows

## supported browsers
+ google chrome
+ google chrome canary [^1]
+ chromium
+ firefox
+ firefox developer [^1]
+ firefox nightly [^1]
+ safari [^2]
+ opera
+ opera beta
+ opera developer
+ internet explorer [^3]
+ microsoft edge
+ microsoft edge beta
+ microsoft edge canary [^1]
+ microsoft edge developer
+ brave
+ brave beta
+ brave nightly
+ vivaldi [^4]
+ vivaldi snapshot [^4]
+ min
+ arc [^2]
+ kosmik [^2]
+ pale moon [^1]
+ shift [^1]
+ DuckDuckGo [^1]
[^1]: only for mac and windows
[^2]: only for mac
[^3]: only for windows
[^4]: windows has restrictions

> [!NOTE]
> Firefox beta, developer and nightly are portable versions in linux, these cannot be installed through package managers.  
> Identification of these versions (as kind of local installations) is not supported by this library.

> [!NOTE]
> Vivaldi stable and snapshot cannot be installed simultaneously on windows. Any of them counts as vivaldi after installation, only the application icon and version number differ between these, but only one instance can be used.   
> For identification, it does not matter which one is installed, it is detected as vivaldi.

> [!NOTE]
> Kosmik is partially supported by mac. Identification works but from its specific nature, browser cannot be set as default currently.

> [!NOTE]
> Pale moon is not supported by linux as it behaves as a kind of local installation.

> [!IMPORTANT]
> **Firefox beta is not supported** in any of the operating systems as it is almost identical with the stable version.
> + Beta and stable versions use the same naming convention. For proper working, make sure that either stable or beta version is installed but not both.
> + For mac, you need to add a different application name for beta if you have already installed the stable version previously.  
> + By default, in windows, beta is installed into a different location than stable: `Application Data`.
> 
> Technical naming is the same, so python is not able to make proper difference between these versions. It is quite likely that you get beta details for stable version and vice versa. To avoid this inconsistent behaviour, **do not install firefox stable and beta** altogether.

## how to install?
```bash
pip install installed_browsers
```

## usage
Use the `name` field returned by `browsers()` as the key for single-browser queries.
On Windows, `"unknown"` marks an unrecognized client. Use its `description` and `location` directly
from the list. Multiple clients can share this label, so single-browser queries ignore it.
When registrations point to the same executable, Windows prefers a recognized name, then a user
registration over a machine-wide registration.
Linux and macOS also accept `vivaldi` for `vivaldi-stable`. Windows uses `vivaldi` for both channels.

If a browser is missing, `do_i_have_installed()` returns `False` and the details and version queries return
`"Browser is not installed."`. An installed browser with an unreadable version has an empty `version` string.
If several installations match, the details and version queries use the first matching installation.

### import
```python
import installed_browsers
```
### identify installed browsers
Yields one dictionary per detected browser installation. The `location` field contains the executable path
without startup arguments. For Safari it contains the application bundle path.
```python
import installed_browsers

print(list(installed_browsers.browsers()))
```
#### output
```
[{'name': 'chrome', 'description': 'Google Chrome', 'version': '123.0.6312.58', 'location': '/usr/bin/google-chrome-stable'},
{'name': 'firefox', 'description': 'Firefox Web Browser', 'version': '124.0', 'location': '/usr/bin/firefox'}]
```
### identify default browser
Returns the default browser description. If no default is set or its configuration is missing,
the result is `"No browser is set to default."`. On Windows, an unrecognized default returns `"unknown"`.
```python
import installed_browsers

print(installed_browsers.what_is_the_default_browser())
```
#### output
```
Google Chrome
```
### check if browser is installed
Returns `True` if the browser is installed.
```python
import installed_browsers

print(installed_browsers.do_i_have_installed("chrome"))
```
#### output
```
True
```
### get specific browser details
Returns a dictionary containing the browser name, description, version and location.
```python
import installed_browsers

print(installed_browsers.give_me_details_of("chrome"))
```
#### output
```
{'name': 'chrome', 'description': 'Google Chrome', 'version': '123.0.6312.58', 'location': '/usr/bin/google-chrome-stable'}
```
### get specific browser version
Returns a dictionary containing browser version.
```python
import installed_browsers

print(installed_browsers.get_version_of("chrome"))
```
#### output
```
{'version': '123.0.6312.58'}
```
## references
Thanks for the inspiration to [Ronie Martinez](https://github.com/roniemartinez/browsers).
