import json
import time
import requests


DEFAULT_SERVER = "http://127.0.0.1:8080"
class AnyType(str):
    def __ne__(self, other):
        return False

ANY_TYPE = AnyType("*")

def get_model_list():

    try:
        response = requests.get(
            f"{DEFAULT_SERVER}/models",
            timeout=10
        )

        response.raise_for_status()

        data = response.json()

        models = []

        for item in data.get("data", []):
            model_id = item.get("id")

            if model_id:
                models.append(model_id)

        models.sort()

        if not models:
            return ["<no_models_found>"]

        return models

    except Exception as e:

        return [
            f"<connection_error: {str(e)}>"
        ]


class LlamaRouterControl:

    @classmethod
    def INPUT_TYPES(cls):

        return {
            "required": {
 
                "server_url": (
                    "STRING",
                    {
                        "default": DEFAULT_SERVER
                    }
                ),

                "model_name": (
                    get_model_list(),
                ),

                "action": (
                    [
                        "status",
                        "load",
                        "unload",
                    ],
                ),

                "wait_until_loaded": (
                    "BOOLEAN",
                    {
                        "default": True
                    }
                ),

                "timeout_seconds": (
                    "INT",
                    {
                        "default": 300,
                        "min": 1,
                        "max": 3600,
                        "step": 1
                    }
                ),
            },

            "optional": {
                "trigger": (ANY_TYPE,),
            }
        }

    RETURN_TYPES = (
        ANY_TYPE,
        "STRING",
        "STRING",
    )

    RETURN_NAMES = (
        "trigger",
        "status",
        "json",
    )
    FUNCTION = "execute"

    CATEGORY = "LLM/Llama Router"

    @staticmethod
    def get_status(
        server_url,
        model_name
    ):

        response = requests.get(
            f"{server_url.rstrip('/')}/models",
            timeout=10
        )

        response.raise_for_status()

        data = response.json()

        for item in data.get("data", []):

            if item.get("id") != model_name:
                continue

            status = item.get("status", {})

            if isinstance(status, dict):
                status_value = status.get(
                    "value",
                    "unknown"
                )
            else:
                status_value = str(status)

            return (
                status_value,
                item
            )

        return (
            "not_found",
            {}
        )

    @staticmethod
    def _is_loaded(status):

        return str(status).lower() in (
            "loaded",
            "ready",
        )

    @staticmethod
    def _already_loaded_result(trigger, info):

        return (
            trigger,
            "already_loaded",
            json.dumps(
                {
                    "success": True,
                    "status": "already_loaded",
                    "message": "既にロード済みです",
                    "model": info,
                },
                indent=2,
                ensure_ascii=False
            )
        )

    def _wait_until_loaded(
        self,
        server_url,
        model_name,
        timeout_seconds
    ):

        deadline = (
            time.time()
            + timeout_seconds
        )

        while True:

            status, info = self.get_status(
                server_url,
                model_name
            )

            if self._is_loaded(status):
                return info

            if time.time() >= deadline:
                return None

            time.sleep(1)

    def execute(
        self,
        server_url,
        model_name,
        action,
        wait_until_loaded,
        timeout_seconds,
        trigger=None,
    ):

        print(
            f"[RouterControl] "
            f"action={action} "
            f"model={model_name}"
        )

        server_url = server_url.rstrip("/")

        try:

            if action == "status":

                status, info = self.get_status(
                    server_url,
                    model_name
                )

                return (
                    trigger,
                    status,
                    json.dumps(
                        info,
                        indent=2,
                        ensure_ascii=False
                    )
                )

            if action == "load":

                current_status, info = self.get_status(
                    server_url,
                    model_name
                )

                if self._is_loaded(current_status):

                    return self._already_loaded_result(
                        trigger,
                        info
                    )

                if str(current_status).lower() == "loading":

                    if not wait_until_loaded:

                        return (
                            trigger,
                            "loading",
                            json.dumps(
                                info,
                                indent=2,
                                ensure_ascii=False
                            )
                        )

                    info = self._wait_until_loaded(
                        server_url,
                        model_name,
                        timeout_seconds
                    )

                    if info is None:

                        raise RuntimeError(
                            f"Timeout waiting for model '{model_name}' to load"
                        )

                    return (
                        trigger,
                        "loaded",
                        json.dumps(
                            info,
                            indent=2,
                            ensure_ascii=False
                        )
                    )

            endpoint = {
                "load": "/models/load",
                "unload": "/models/unload",
            }[action]

            try:

                response = requests.post(
                    f"{server_url}{endpoint}",
                    json={
                        "model": model_name
                    },
                    timeout=timeout_seconds
                )

                response.raise_for_status()

            except requests.HTTPError as e:

                # The model may have finished loading between the
                # status check above and this request. llama-server
                # replies with an error in that case, but for this
                # node it is a successful, already-loaded state.
                error_text = ""

                if e.response is not None:
                    error_text = e.response.text or ""

                if (
                    action == "load"
                    and "already loaded" in error_text.lower()
                ):

                    current_status, info = self.get_status(
                        server_url,
                        model_name
                    )

                    if self._is_loaded(current_status):

                        return self._already_loaded_result(
                            trigger,
                            info
                        )

                raise

            result_json = response.json()

            if (
                action == "load"
                and wait_until_loaded
            ):

                info = self._wait_until_loaded(
                    server_url,
                    model_name,
                    timeout_seconds
                )

                if info is None:

                    raise RuntimeError(
                        f"Timeout waiting for model '{model_name}' to load"
                    )

                return (
                    trigger,
                    "loaded",
                    json.dumps(
                        result_json,
                        indent=2,
                        ensure_ascii=False
                    )
                )

            status, info = self.get_status(
                server_url,
                model_name
            )

            return (
                trigger,
                status,
                json.dumps(
                    info,
                    indent=2,
                    ensure_ascii=False
                )
            )

        except Exception as e:

            return (
                trigger,
                "error",
                str(e)
            )


NODE_CLASS_MAPPINGS = {
    "LlamaRouterControl": LlamaRouterControl
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LlamaRouterControl": "Llama Router Control"
}