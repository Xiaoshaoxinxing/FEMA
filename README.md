# FEMA: Emotion-Driven Personification in Generative Agents

🎉 Accepted by IJCNN 2025! 🎉

## Overview
This repository contains the implementation of the FEMA framework, which enables generative agents to exhibit human-like emotional perception and expression. The goal of FEMA is to enhance the realism of agents by incorporating emotional variability and personality-driven responses, making interactions more engaging and contextually relevant.

## Features
- **Emotion Perception and Expression**: Agents perceive and express a range of emotions, ensuring human-like interactions.
- **Personality Customization**: Each agent can be tailored to a specific personality, influencing their behavior and responses.
- **Contextual Awareness**: The framework leverages conversation history and virtual time, ensuring agents' responses are coherent and emotionally consistent.

## Installation

Follow these steps to set up FEMA from the repository root.

1. **Clone the repository**:
    ```bash
    git clone https://github.com/Xiaoshaoxinxing/FEMA.git
    cd FEMA
    ```

2. **Create and activate a Python virtual environment**:
    ```bash
    python -m venv .venv
    ```

    On Windows:
    ```bash
    .venv\Scripts\activate
    ```

    On macOS/Linux:
    ```bash
    source .venv/bin/activate
    ```

3. **Install Python dependencies**:
    ```bash
    pip install -r requirements.txt
    ```

    The code also imports `sklearn.preprocessing` in `agent_emotional.py`. If scikit-learn is not already installed in your environment, install it with:
    ```bash
    pip install scikit-learn
    ```

4. **Download the sentence-transformers model**:
    The agent memory code loads the embedding model from `./Models/all-MiniLM-L6-v2`.

    Create the model directory:
    ```bash
    mkdir Models
    ```

    Download `sentence-transformers/all-MiniLM-L6-v2` from the [Hugging Face model hub](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2), then place the model files in:
    ```text
    Models/all-MiniLM-L6-v2
    ```

5. **Configure the OpenAI API key**:
    Open `llm_base.py` and set your API key in the `OpenAI` client configuration:
    ```python
    client = OpenAI(
        api_key="your_openai_api_key",
    )
    ```

6. **Check the project data folders**:
    The Flask app and simulation code read and write JSON data under these paths:
    ```text
    Output/Agents/
    Output/GlobalContext/
    Output/Tweets/
    Output/events.txt
    ```

    The repository includes sample output files. Keep this `Output` structure in place when running the web interface or simulations.

7. **Run the web server**:
    ```bash
    python server.py
    ```

    The server starts on port `7382`. Open the web interface at:
    ```text
    http://127.0.0.1:7382/
    ```

    The Flask templates are in `templates/`, and static assets are in `static/`.

8. **Optional: run a simulation script directly**:
    ```bash
    python main.py
    ```

    `main.py` reads events from `Output/events.txt` and writes generated agent, tweet, global context, and virtual time data back into the `Output/` folders.

## Usage
After running the server, you can interact with the agents via provided API endpoints or the web interface. The system allows for agent configuration and personalization, enabling you to observe how they respond to various scenarios with emotional and logical coherence.

## Configuration
- **Agents**: Define and modify agents' emotional states, personalities, and behavior in the configuration files.
- **Global Context**: The system tracks virtual time and conversation history, which influences how agents generate responses based on their mood and experiences.

## Contributions
We encourage contributions from the community. Feel free to submit issues, feature requests, or pull requests to help improve the framework.

## License
This project is licensed under the MIT License. See the `LICENSE` file for more details.

## Acknowledgements
This project uses OpenAI's GPT models and other open-source libraries. Special thanks to the open-source community for their continuous contributions.
